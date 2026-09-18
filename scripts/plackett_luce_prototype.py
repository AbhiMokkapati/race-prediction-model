"""
Standalone prototype for deriving race-relative, calibrated probabilities
from independent per-driver model scores via a Plackett-Luce model - meant
to validate the math BEFORE building the full learning-to-rank pipeline.

Doesn't touch any production model/data files. Uses the already-retrained
Winner/Podium classifiers purely as a source of per-driver "scores" to
convert - a real ranker would replace predict_proba() as the score source,
but the PL probability-derivation logic downstream is identical either way,
so validating it here is representative.

Usage: python scripts/plackett_luce_prototype.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from model import load_model
from feature_engineering import prepare_features

TEST_YEAR = 2023
N_SIMULATIONS = 5000
RNG = np.random.default_rng(42)


def logit(p, eps=1e-6):
    p = np.clip(p, eps, 1 - eps)
    return np.log(p / (1 - p))


def pl_win_probabilities(scores):
    """
    Closed-form Plackett-Luce top-1 (win) marginal: softmax over scores.
    scores: array of per-driver strengths (already on a log scale, e.g.
    logit(p) or a raw ranker score) for ONE race.
    """
    s = scores - scores.max()  # numerical stability, doesn't change softmax
    w = np.exp(s)
    return w / w.sum()


def pl_simulate_full_order_probabilities(scores, n_sims=N_SIMULATIONS, rng=RNG):
    """
    Monte Carlo estimate of P(finish k-th) for every k, for every driver in
    one race, by repeatedly sampling a full order from the Plackett-Luce
    model: pick the winner via softmax over all remaining drivers' strengths,
    remove them, repeat for 2nd, 3rd, ... This is the standard PL sampling
    procedure (sequential Luce's-choice-axiom draws) and is what a full
    ranker-based pipeline would use to get podium / full-grid probabilities,
    not just a win probability.

    Returns:
        (n_drivers, n_drivers) array `finish_prob[i, k]` = probability driver
        i finishes in position k+1, estimated from n_sims simulated races.
    """
    n = len(scores)
    strengths = np.exp(scores - scores.max())
    counts = np.zeros((n, n))

    for _ in range(n_sims):
        remaining = list(range(n))
        w = strengths.copy()
        for pos in range(n):
            probs = w[remaining]
            probs = probs / probs.sum()
            choice_idx = rng.choice(len(remaining), p=probs)
            driver = remaining.pop(choice_idx)
            counts[driver, pos] += 1

    return counts / n_sims


def brier_score(predicted, actual):
    return float(np.mean((np.asarray(predicted) - np.asarray(actual)) ** 2))


def naive_l1_normalize(p):
    total = p.sum()
    return p / total if total > 0 else p


def main():
    df = pd.read_csv('training_data.csv')
    test_df = df[df['Year'] == TEST_YEAR].copy()

    winner_model = load_model('model.pkl')
    podium_model = load_model('model_podium.pkl')

    X_win, y_win = prepare_features(test_df, target='Winner')
    X_win = X_win.reindex(columns=winner_model.feature_names_in_, fill_value=0)
    X_pod, y_pod = prepare_features(test_df, target='Podium')
    X_pod = X_pod.reindex(columns=podium_model.feature_names_in_, fill_value=0)

    raw_win_p = winner_model.predict_proba(X_win)[:, 1]
    raw_podium_p = podium_model.predict_proba(X_pod)[:, 1]

    test_df = test_df.reset_index(drop=True)
    test_df['raw_win_p'] = raw_win_p
    test_df['raw_podium_p'] = raw_podium_p
    test_df['y_win'] = y_win.reset_index(drop=True)
    test_df['y_podium'] = y_pod.reset_index(drop=True)

    races = test_df.groupby(['Year', 'Circuit'])

    rows = []
    race_sum_checks = []

    for (year, circuit), race_df in races:
        race_df = race_df.reset_index(drop=True)
        n = len(race_df)
        if n < 2:
            continue

        raw_p = race_df['raw_win_p'].values
        pl_scores = logit(raw_p)  # log-odds -> PL strength scale

        pl_win = pl_win_probabilities(pl_scores)
        naive_win = naive_l1_normalize(raw_p)

        race_sum_checks.append(('win', circuit, pl_win.sum(), naive_win.sum()))

        finish_probs = pl_simulate_full_order_probabilities(pl_scores)
        pl_podium = finish_probs[:, :3].sum(axis=1)  # P(finish 1st, 2nd, or 3rd)

        raw_podium_p_race = race_df['raw_podium_p'].values
        naive_podium = naive_l1_normalize(raw_podium_p_race) * 3  # 3 podium slots per race

        race_sum_checks.append(('podium', circuit, pl_podium.sum(), raw_podium_p_race.sum()))

        for i in range(n):
            rows.append({
                'Circuit': circuit, 'Driver': race_df.loc[i, 'Driver'],
                'y_win': race_df.loc[i, 'y_win'], 'y_podium': race_df.loc[i, 'y_podium'],
                'raw_win_p': raw_p[i], 'naive_win_p': naive_win[i], 'pl_win_p': pl_win[i],
                'raw_podium_p': raw_podium_p_race[i], 'naive_podium_p': naive_podium[i],
                'pl_podium_p': pl_podium[i],
            })

    result = pd.DataFrame(rows)

    print(f"Test year: {TEST_YEAR}, races evaluated: {result['Circuit'].nunique()}, rows: {len(result)}\n")

    print("=== Sanity check: do per-race probabilities sum to the right total? ===")
    checks = pd.DataFrame(race_sum_checks, columns=['target', 'circuit', 'method_a_sum', 'method_b_sum'])
    for target in ('win', 'podium'):
        sub = checks[checks['target'] == target]
        print(f"{target}: method_a (PL) sum per race -> mean={sub['method_a_sum'].mean():.4f}, "
              f"std={sub['method_a_sum'].std():.4f}  "
              f"(expected {1.0 if target == 'win' else 3.0})")
        print(f"{target}: method_b (naive/raw) sum per race -> mean={sub['method_b_sum'].mean():.4f}, "
              f"std={sub['method_b_sum'].std():.4f}")
    print()

    print("=== Win probability: Brier score (lower is better) ===")
    print(f"raw (unnormalized) predict_proba:      {brier_score(result['raw_win_p'], result['y_win']):.4f}")
    print(f"naive L1 normalization:                {brier_score(result['naive_win_p'], result['y_win']):.4f}")
    print(f"Plackett-Luce (softmax over log-odds):  {brier_score(result['pl_win_p'], result['y_win']):.4f}")
    print()

    print("=== Podium probability: Brier score (lower is better) ===")
    print(f"raw (unnormalized) predict_proba:      {brier_score(result['raw_podium_p'], result['y_podium']):.4f}")
    print(f"naive L1 normalization (x3):            {brier_score(result['naive_podium_p'], result['y_podium']):.4f}")
    print(f"Plackett-Luce (MC simulation, top-3):    {brier_score(result['pl_podium_p'], result['y_podium']):.4f}")
    print()

    print("=== Calibration: predicted win-probability decile vs actual win rate ===")
    result['win_decile'] = pd.qcut(result['pl_win_p'], 5, duplicates='drop')
    calib = result.groupby('win_decile', observed=True).agg(
        n=('y_win', 'size'), mean_predicted=('pl_win_p', 'mean'), actual_rate=('y_win', 'mean'))
    print(calib)
    print()

    print("=== Example race: full finishing-order probability sanity check ===")
    example_circuit = result['Circuit'].iloc[0]
    example = result[result['Circuit'] == example_circuit].sort_values('pl_win_p', ascending=False)
    print(f"Circuit: {example_circuit}")
    print(example[['Driver', 'raw_win_p', 'pl_win_p', 'pl_podium_p', 'y_win', 'y_podium']].to_string(index=False))


if __name__ == '__main__':
    main()
