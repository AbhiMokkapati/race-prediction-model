import argparse
import json
import os
import pandas as pd
import fastf1
from config import CACHE_DIR, ANALYSIS_YEARS
from data_collection import build_training_dataset
from feature_engineering import prepare_features, prepare_ranking_features, time_split_years
from model import train_model, save_model, load_model, plot_feature_importance
from ranking import train_ranker, _time_based_group_split
from predict import predict_upcoming_race, predict_qualifying, visualize_predictions, predict_2025_season
from track_visualization import animate_race

# Enable cache
fastf1.Cache.enable_cache(CACHE_DIR)

# Model file per prediction target. 'model.pkl' keeps its original name for
# backward compatibility with earlier saved models / external scripts.
MODEL_FILES = {'Winner': 'model.pkl', 'Podium': 'model_podium.pkl', 'Pole': 'model_pole.pkl'}

# Ranker model files - one race-order ranker covers Winner+Podium, one
# qualifying-order ranker replaces Pole. See ranking.py for why a single
# race-relative ranking replaces training three independent classifiers.
RANKER_FILES = {'Race': 'model_race_ranker.pkl', 'Quali': 'model_quali_ranker.pkl'}

TRAINING_DATA_CSV = 'training_data.csv'
MODEL_META_JSON = 'model_meta.json'

def train(reuse_dataset=False):
    """
    Train Winner, Podium, and Pole models from a single shared dataset.

    Args:
        reuse_dataset (bool): if True and 'training_data.csv' exists, reuse it
            instead of rebuilding from FastF1 - useful for a quick retrain
            after a feature/label fix that doesn't require refetching data.
    """
    if reuse_dataset and os.path.exists(TRAINING_DATA_CSV):
        print(f"Reusing existing dataset from '{TRAINING_DATA_CSV}'...")
        training_data = pd.read_csv(TRAINING_DATA_CSV)
    else:
        print("Building training dataset...")
        training_data = build_training_dataset(years=ANALYSIS_YEARS)
        training_data.to_csv(TRAINING_DATA_CSV, index=False)
        print(f"Dataset saved to '{TRAINING_DATA_CSV}' for reuse (train(reuse_dataset=True))")

    train_years, _ = time_split_years(training_data['Year'])

    models = {}
    for target, model_filename in MODEL_FILES.items():
        print(f"\nPreparing features for '{target}' model...")
        X, y = prepare_features(training_data, target=target, train_years=train_years)

        print(f"Training '{target}' model...")
        model, feature_importance = train_model(X, y, years=training_data['Year'])

        plot_feature_importance(
            feature_importance,
            save_path=f'feature_importance_{target.lower()}.png',
            title=f"Top Features - {target} Model"
        )

        save_model(model, filename=model_filename)
        print(f"Model saved to '{model_filename}'")
        models[target] = model

    return models

def train_rankers(reuse_dataset=True, workers=1):
    """
    Train the race-order and qualifying-order rankers from a single shared
    dataset. Separate from train() (the Winner/Podium/Pole classifiers) so
    both approaches can exist side by side - the classifiers' saved models
    aren't touched by this.

    Args:
        reuse_dataset (bool): if True and 'training_data.csv' exists, reuse
            it instead of rebuilding from FastF1. Defaults to True here
            (unlike train()) since the ranking targets need no data/features
            beyond what's already in the CSV - just a different label/
            grouping framing of the same rows.
    """
    if reuse_dataset and os.path.exists(TRAINING_DATA_CSV):
        print(f"Reusing existing dataset from '{TRAINING_DATA_CSV}'...")
        training_data = pd.read_csv(TRAINING_DATA_CSV)
    else:
        print("Building training dataset...")
        training_data = build_training_dataset(
            years=ANALYSIS_YEARS, workers=workers,
            checkpoint_dir=os.path.join(CACHE_DIR, 'dataset_parts'))
        training_data.to_csv(TRAINING_DATA_CSV, index=False)
        print(f"Dataset saved to '{TRAINING_DATA_CSV}' for reuse")

    train_years, _ = time_split_years(training_data['Year'])

    models = {}
    held_out_years = None
    for target, model_filename in RANKER_FILES.items():
        print(f"\nPreparing ranking features for '{target}' ranker...")
        X, y, group_sizes, meta = prepare_ranking_features(
            training_data, target=target, train_years=train_years)

        print(f"Training '{target}' ranker...")
        model, feature_importance, metrics = train_ranker(X, y, group_sizes, meta['Year'])

        plot_feature_importance(
            feature_importance,
            save_path=f'feature_importance_{target.lower()}_ranker.png',
            title=f"Top Features - {target} Ranker"
        )

        save_model(model, filename=model_filename)
        print(f"Model saved to '{model_filename}'")
        models[target] = model

        if held_out_years is None:
            *_, trained, held_out_years = _time_based_group_split(meta['Year'], group_sizes)
            trained_years = trained

    # The backtest labels seasons as "trained on" vs "held out" from this file,
    # so it must always describe the models that were just saved.
    with open(MODEL_META_JSON, 'w') as f:
        json.dump({"trainedYears": [int(y) for y in trained_years],
                   "heldOutYears": [int(y) for y in held_out_years]}, f, indent=2)
    print(f"Wrote '{MODEL_META_JSON}' (held-out seasons: {held_out_years})")

    return models

def _load_optional_model(filename):
    """Load a model file if it exists, else warn and return None so the
    caller can fall back gracefully (e.g. before this target's first train)."""
    if os.path.exists(filename):
        return load_model(filename)
    print(f"Warning: '{filename}' not found - run 'train' to generate it. Skipping.")
    return None

def predict(circuit_name, year, event_name, model_path=None):
    """Make predictions for an upcoming race: pole/grid, win, and podium"""
    # Load Winner model (required)
    model = load_model(model_path) if model_path else load_model(MODEL_FILES['Winner'])

    # Podium and Pole models are optional - only present after a retrain
    # with this feature, so degrade gracefully if they're missing.
    podium_model = _load_optional_model(MODEL_FILES['Podium'])
    pole_model = _load_optional_model(MODEL_FILES['Pole'])

    if pole_model is not None:
        print("\nPredicted Grid Order (Pole / Qualifying):")
        grid_predictions = predict_qualifying(pole_model, circuit_name, year, event_name)
        for _, row in grid_predictions.iterrows():
            print(f"P{row['PredictedGridPosition']}: {row['Driver']} ({row['Team']}) - "
                  f"{row['PoleProbability']:.2%} pole probability")

    # Make race predictions
    predictions = predict_upcoming_race(model, circuit_name, year, event_name, podium_model=podium_model)

    # Display predictions
    print("\nRace Win Probabilities" + (" and Podium Probabilities:" if podium_model is not None else ":"))
    for i, row in predictions.iterrows():
        line = f"{row['Driver']} ({row['Team']}): {row['WinProbability']:.2%} win"
        if podium_model is not None:
            line += f", {row['PodiumProbability']:.2%} podium"
        print(line)

    # Visualize predictions
    visualize_predictions(predictions)
    
    return predictions

def animate(circuit_name, year, event_name, model_path=None):
    """Generate a simulated lap-by-lap race animation for an upcoming race"""
    if model_path:
        model = load_model(model_path)
    else:
        model = load_model()

    predictions = predict_upcoming_race(model, circuit_name, year, event_name)

    print("Rendering race animation...")
    save_path = animate_race(circuit_name, year, predictions)
    print(f"Animation saved to '{save_path}'")

    return save_path

def predict_2025(model_path=None):
    """Predict winners for all circuits in the 2025 season"""
    # Load model
    if model_path:
        model = load_model(model_path)
    else:
        model = load_model()
    
    # Get list of circuits from the 2024 schedule
    schedule = fastf1.get_event_schedule(2024)
    circuit_col = 'CircuitName' if 'CircuitName' in schedule.columns else 'EventName'
    circuits = schedule[circuit_col].unique()
    
    # Make predictions for each circuit
    season_predictions = predict_2025_season(model, circuits)
    
    if not season_predictions.empty:
        # Display predictions
        print("\n2025 Season Predicted Winners:")
        print("=============================")
        for i, row in season_predictions.iterrows():
            print(f"{row['Circuit']}: {row['Driver']} ({row['Team']}) - {row['WinProbability']:.2%}")
        
        # Save to CSV
        season_predictions.to_csv('2025_season_predictions.csv', index=False)
        print("\nPredictions saved to '2025_season_predictions.csv'")
    
    return season_predictions

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='F1 Race Winner Prediction')
    subparsers = parser.add_subparsers(dest='command')
    
    # Train parser
    train_parser = subparsers.add_parser('train', help='Train a new model')

    # Rank-train parser
    trainrank_parser = subparsers.add_parser(
        'trainrank', help='Train the race-order and qualifying-order ranking models')

    # Predict parser
    predict_parser = subparsers.add_parser('predict', help='Make predictions for an upcoming race')
    predict_parser.add_argument('--circuit', required=True, help='Circuit name')
    predict_parser.add_argument('--year', type=int, required=True, help='Year of the race')
    predict_parser.add_argument('--event', required=True, help='Event name')
    predict_parser.add_argument('--model', help='Path to model file')
    
    # 2025 Season prediction parser
    predict_2025_parser = subparsers.add_parser('predict2025', help='Predict winners for all circuits in 2025')
    predict_2025_parser.add_argument('--model', help='Path to model file')

    # Animate parser
    animate_parser = subparsers.add_parser('animate', help='Generate a simulated race animation on the track layout')
    animate_parser.add_argument('--circuit', required=True, help='Circuit name')
    animate_parser.add_argument('--year', type=int, required=True, help='Year of the race')
    animate_parser.add_argument('--event', required=True, help='Event name')
    animate_parser.add_argument('--model', help='Path to model file')

    args = parser.parse_args()

    if args.command == 'train':
        train()
    elif args.command == 'trainrank':
        train_rankers()
    elif args.command == 'predict':
        predict(args.circuit, args.year, args.event, args.model)
    elif args.command == 'predict2025':
        predict_2025(args.model)
    elif args.command == 'animate':
        animate(args.circuit, args.year, args.event, args.model)
    else:
        parser.print_help()