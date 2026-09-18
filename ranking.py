"""
Learning-to-rank model for race/qualifying order, plus Plackett-Luce
probability derivation from a ranker's raw scores.

Replaces training three independent binary classifiers (Winner/Podium/Pole)
with two rankers (race order, qualifying order) that are graded relative to
the other drivers in the same race - so the output is naturally a single
race-relative ordering instead of per-driver probabilities that don't sum to
anything meaningful across the field. See scripts/plackett_luce_prototype.py
for the validation that motivated this approach: on the existing classifiers'
own probabilities, Plackett-Luce derivation already beat both raw and
naively-normalized probabilities on Brier score for both win and podium.
"""
import numpy as np
import pandas as pd
from lightgbm import LGBMRanker

from config import RANDOM_STATE

RANKER_PARAMS = {
    'objective': 'lambdarank',
    'metric': 'ndcg',
    'n_estimators': 100,
    'learning_rate': 0.05,
    'num_leaves': 15,  # small groups (~20 rows/race) - keep trees shallow to avoid overfitting
    'min_child_samples': 5,
    'random_state': RANDOM_STATE,
}

DEFAULT_N_SIMULATIONS = 5000


def _time_based_group_split(years, group_sizes, test_year_fraction=0.2):
    """
    Split (X-row-aligned) years and group_sizes into train/test masks and
    train/test group_sizes, holding out the most recent seasons - same
    approach as model.py's train_model, extended to also slice group_sizes
    consistently (a race's rows must stay together, never split across the
    train/test boundary).
    """
    unique_years = np.sort(years.unique())
    n_test_years = max(1, round(len(unique_years) * test_year_fraction))
    test_years = set(unique_years[-n_test_years:])

    test_mask = years.isin(test_years).values
    train_years_sorted = sorted(set(unique_years) - test_years)

    # group_sizes is aligned to the same (sorted-by-race) row order as X/y/
    # years, so walk it alongside the mask to recover per-group train/test
    # membership without splitting any single race's rows.
    train_groups, test_groups = [], []
    pos = 0
    for size in group_sizes:
        block_is_test = test_mask[pos]
        assert np.all(test_mask[pos:pos + size] == block_is_test), \
            "a race's rows are not contiguous/consistent for train/test split"
        (test_groups if block_is_test else train_groups).append(size)
        pos += size

    return test_mask, np.array(train_groups), np.array(test_groups), train_years_sorted, sorted(test_years)


def train_ranker(X, y, group_sizes, years, test_year_fraction=0.2, params=None):
    """
    Train a LightGBM LambdaMART ranker with a time-based race-level
    train/test split (never splits a single race's drivers across the
    boundary).

    Args:
        X (DataFrame): features, sorted by race (see prepare_ranking_features)
        y (Series): graded relevance labels, same row order as X
        group_sizes (array): driver count per race, in the same race order as X
        years (Series): season year per row, same row order as X
        test_year_fraction (float): fraction of most recent seasons held out
        params (dict): overrides for RANKER_PARAMS

    Returns:
        tuple: (model, feature_importance DataFrame, eval_metrics dict)
    """
    test_mask, train_groups, test_groups, train_years, test_years = _time_based_group_split(
        years, group_sizes, test_year_fraction)

    X_train, X_test = X[~test_mask], X[test_mask]
    y_train, y_test = y[~test_mask], y[test_mask]

    print(f"Time-based split - train years: {train_years}, test years: {test_years}")
    print(f"Train races: {len(train_groups)}, test races: {len(test_groups)}")

    model_params = {**RANKER_PARAMS, **(params or {})}
    model = LGBMRanker(**model_params)
    model.fit(
        X_train, y_train, group=train_groups,
        eval_set=[(X_test, y_test)], eval_group=[test_groups],
        eval_at=[1, 3], eval_metric='ndcg',
    )

    metrics = evaluate_ranker(model, X_test, y_test, test_groups)
    print(f"NDCG@1 (win-ranking quality): {metrics['ndcg@1']:.4f}")
    print(f"NDCG@3 (podium-ranking quality): {metrics['ndcg@3']:.4f}")
    print(f"Top-1 hit rate (predicted #1 actually finished P1): {metrics['top1_hit_rate']:.4f}")
    print(f"Top-3 precision (of predicted top 3, how many actually podiumed): {metrics['top3_precision']:.4f}")
    print(f"Mean per-race Spearman rank correlation: {metrics['mean_spearman']:.4f}")

    feature_importance = pd.DataFrame({
        'Feature': X.columns,
        'Importance': model.feature_importances_,
    }).sort_values('Importance', ascending=False)

    print("Top 10 Important Features:")
    print(feature_importance.head(10))

    return model, feature_importance, metrics


def evaluate_ranker(model, X_test, y_test, test_groups):
    """
    Ranking-appropriate metrics (classification accuracy/AUC don't apply to
    a ranker): NDCG@1/@3 from LightGBM's own eval, plus hand-rolled top-1
    hit rate, top-3 precision, and mean per-race Spearman correlation
    between predicted and actual relevance order - the latter two read more
    directly as "would you have trusted this prediction" than NDCG does.
    """
    scores = model.predict(X_test)
    y_test = np.asarray(y_test)

    ndcg_results = model.evals_result_['valid_0']
    ndcg1 = ndcg_results['ndcg@1'][-1]
    ndcg3 = ndcg_results['ndcg@3'][-1]

    top1_hits, top3_hits, spearmans = [], [], []
    pos = 0
    for size in test_groups:
        s = scores[pos:pos + size]
        y = y_test[pos:pos + size]
        pos += size
        if size < 2:
            continue

        pred_order = np.argsort(-s)
        actual_winner_grade = y.max()
        top1_hits.append(int(y[pred_order[0]] == actual_winner_grade))

        # "Podium" grades are the top 3 possible relevance values (5,4,3 in
        # the default grading) - approximate "actually podiumed" as being
        # among the 3 highest-relevance rows in this race.
        actual_top3_idx = set(np.argsort(-y)[:3])
        pred_top3_idx = set(pred_order[:3])
        top3_hits.append(len(actual_top3_idx & pred_top3_idx) / 3)

        if np.std(y) > 0 and np.std(s) > 0:
            spearmans.append(pd.Series(s).corr(pd.Series(y), method='spearman'))

    return {
        'ndcg@1': float(ndcg1),
        'ndcg@3': float(ndcg3),
        'top1_hit_rate': float(np.mean(top1_hits)) if top1_hits else float('nan'),
        'top3_precision': float(np.mean(top3_hits)) if top3_hits else float('nan'),
        'mean_spearman': float(np.mean(spearmans)) if spearmans else float('nan'),
    }


def pl_win_probabilities(scores):
    """
    Closed-form Plackett-Luce top-1 (win) marginal: softmax over a single
    race's ranker scores. Always sums to exactly 1 across the race, by
    construction - no post-hoc normalization needed.
    """
    scores = np.asarray(scores, dtype=float)
    s = scores - scores.max()
    w = np.exp(s)
    return w / w.sum()


def pl_simulate_finish_probabilities(scores, n_sims=DEFAULT_N_SIMULATIONS, rng=None):
    """
    Monte Carlo estimate of P(finish k-th) for every k, for every driver in
    one race, by repeatedly sampling a full order from the Plackett-Luce
    model: pick the winner via softmax over all remaining drivers'
    strengths, remove them, repeat for 2nd, 3rd, ... This is the standard
    sequential Luce's-choice-axiom sampling procedure, and is what gives a
    calibrated podium (or any other threshold) probability without training
    a second model for it.

    Args:
        scores (array): one race's raw ranker scores
        n_sims (int): number of simulated full orderings
        rng (np.random.Generator): defaults to a fresh default_rng() (not
            seeded - callers doing anything reproducibility-sensitive, e.g.
            tests, should pass their own)

    Returns:
        (n_drivers, n_drivers) array `finish_prob[i, k]` = probability
        driver i finishes in position k+1
    """
    scores = np.asarray(scores, dtype=float)
    rng = rng or np.random.default_rng()
    n = len(scores)
    strengths = np.exp(scores - scores.max())
    counts = np.zeros((n, n))

    for _ in range(n_sims):
        remaining = list(range(n))
        for pos in range(n):
            w = strengths[remaining]
            probs = w / w.sum()
            choice_idx = rng.choice(len(remaining), p=probs)
            driver = remaining.pop(choice_idx)
            counts[driver, pos] += 1

    return counts / n_sims


def pl_podium_probabilities(scores, n_sims=DEFAULT_N_SIMULATIONS, rng=None):
    """P(finish in the top 3) per driver, via pl_simulate_finish_probabilities."""
    finish_probs = pl_simulate_finish_probabilities(scores, n_sims=n_sims, rng=rng)
    return finish_probs[:, :3].sum(axis=1)
