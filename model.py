import pickle
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split, GridSearchCV
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, roc_auc_score
import matplotlib.pyplot as plt
from config import MODEL_PARAMS, RANDOM_STATE

def train_model(X, y, years=None, tune_hyperparams=False, test_year_fraction=0.2):
    """
    Train a model on the given data.

    Args:
        X (DataFrame): Features
        y (Series): Target variable
        years (Series): Season year aligned with X/y, used for a time-based
            train/test split. If None, falls back to a random split.
        tune_hyperparams (bool): Whether to tune hyperparameters
        test_year_fraction (float): Fraction of the most recent seasons held
            out as the test set when `years` is provided

    Returns:
        tuple: Trained model and feature importance
    """
    if years is not None:
        # Time-based split: hold out the most recent seasons instead of a
        # random split, so evaluation reflects predicting genuinely future
        # races rather than leaking later-season information into training.
        unique_years = np.sort(years.unique())
        n_test_years = max(1, round(len(unique_years) * test_year_fraction))
        test_years = set(unique_years[-n_test_years:])

        test_mask = years.isin(test_years)
        X_train, X_test = X[~test_mask], X[test_mask]
        y_train, y_test = y[~test_mask], y[test_mask]

        print(f"Time-based split - train years: {sorted(set(unique_years) - test_years)}, "
              f"test years: {sorted(test_years)}")
    else:
        # Fallback: random split
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=RANDOM_STATE, stratify=y
        )

    # Handle class imbalance - race winners are rare. Compute per-sample
    # weights (GradientBoostingClassifier has no class_weight param) and pass
    # them into fit() below so the correction actually takes effect.
    n_pos = np.sum(y_train)
    n_neg = len(y_train) - n_pos
    pos_weight = n_neg / n_pos if n_pos > 0 else 1.0
    sample_weight = np.where(y_train == 1, pos_weight, 1.0)

    print(f"Class weights: {{0: 1.0, 1: {pos_weight}}}")

    if tune_hyperparams:
        # Tune hyperparameters with GridSearchCV
        param_grid = {
            'n_estimators': [50, 100, 150],
            'learning_rate': [0.05, 0.1, 0.15],
            'max_depth': [3, 5, 7],
            'min_samples_split': [2, 5, 10],
            'subsample': [0.8, 1.0]
        }

        grid_search = GridSearchCV(
            GradientBoostingClassifier(random_state=RANDOM_STATE),
            param_grid=param_grid,
            cv=5,
            scoring='roc_auc',
            n_jobs=-1
        )

        grid_search.fit(X_train, y_train, sample_weight=sample_weight)

        print(f"Best parameters: {grid_search.best_params_}")
        model = grid_search.best_estimator_
    else:
        # Use provided parameters with class weights
        model_params = MODEL_PARAMS.copy()
        model_params['subsample'] = 0.8  # Reduce overfitting

        model = GradientBoostingClassifier(**model_params)
        model.fit(X_train, y_train, sample_weight=sample_weight)

    # Evaluate
    y_pred = model.predict(X_test)
    y_proba = model.predict_proba(X_test)[:, 1]
    
    accuracy = accuracy_score(y_test, y_pred)
    auc = roc_auc_score(y_test, y_proba) if len(np.unique(y_test)) > 1 else np.nan
    report = classification_report(y_test, y_pred)
    conf_matrix = confusion_matrix(y_test, y_pred)
    
    print(f"Model Accuracy: {accuracy:.4f}")
    print(f"ROC AUC Score: {auc:.4f}")
    print(f"Classification Report:\n{report}")
    print(f"Confusion Matrix:\n{conf_matrix}")
    
    # Feature importance
    feature_importance = pd.DataFrame({
        'Feature': X.columns,
        'Importance': model.feature_importances_
    }).sort_values('Importance', ascending=False)
    
    print("Top 10 Important Features:")
    print(feature_importance.head(10))
    
    return model, feature_importance

def save_model(model, filename='model.pkl'):
    """Save model to file"""
    with open(filename, 'wb') as file:
        pickle.dump(model, file)
        
def load_model(filename='model.pkl'):
    """Load model from file"""
    with open(filename, 'rb') as file:
        return pickle.load(file)

def plot_feature_importance(feature_importance, top_n=15, save_path='feature_importance.png', title=None):
    """Plot feature importance"""
    plt.figure(figsize=(10, 8))
    top_features = feature_importance.head(top_n)
    plt.barh(top_features['Feature'], top_features['Importance'])
    plt.xlabel('Importance')
    plt.title(title or f'Top {top_n} Important Features')
    plt.tight_layout()
    plt.savefig(save_path)
    plt.show()
    plt.close()