import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import fastf1
import fastf1.plotting
from matplotlib.colors import LinearSegmentedColormap
from team_colors import get_team_color

def enhanced_prediction_visualization(predictions, save_path='enhanced_win_probabilities.png'):
    """
    Create an enhanced visualization of race win probabilities with team colors
    
    Args:
        predictions (DataFrame): DataFrame with Driver, Team, and WinProbability columns
        save_path (str): Path to save the visualization
    """
    # Set up the fastf1 plotting theme
    fastf1.plotting.setup_mpl(mpl_timedelta_support=False, misc_mpl_mods=False)
    
    # Sort by win probability
    sorted_predictions = predictions.sort_values('WinProbability', ascending=False)
    
    # Get team colors
    team_colors = {team: get_team_color(team) for team in sorted_predictions['Team'].unique()}

    # Create figure with a black background
    plt.figure(figsize=(12, 8))
    plt.style.use('dark_background')
    
    # Define a minimum visible value for the plot
    min_visible_value = 0.005
    plot_values = sorted_predictions['WinProbability'].copy()
    plot_values = np.maximum(plot_values, min_visible_value)
    
    # Create horizontal bar chart with team colors
    bars = plt.barh(
        sorted_predictions['Driver'],
        plot_values,
        color=[team_colors[team] for team in sorted_predictions['Team']],
        height=0.7,
        alpha=0.9
    )
    
    # Add percentage labels
    for i, bar in enumerate(bars):
        value = sorted_predictions['WinProbability'].iloc[i]
        # Only add text if there's a non-zero probability
        if value >= 0.001:  # 0.1% threshold
            plt.text(
                bar.get_width() + 0.01,
                bar.get_y() + bar.get_height()/2,
                f"{value:.1%}",
                va='center',
                color='white',
                fontweight='bold'
            )
    
    # Add grid for readability
    plt.grid(axis='x', linestyle='--', alpha=0.3)
    
    # Add team indicator next to driver name
    for i, (_, row) in enumerate(sorted_predictions.iterrows()):
        y_pos = i
        plt.text(
            -0.01,  # Slightly to the left of the bar
            y_pos,
            f"{row['Team']}",
            ha='right',
            va='center',
            color=team_colors[row['Team']],
            fontsize=8,
            alpha=0.7
        )
    
    # Adjust plot styling
    plt.xlabel('Win Probability', fontsize=12)
    plt.title('F1 Race Win Probability Predictions', fontsize=16, pad=20)
    plt.tight_layout()
    
    # Save the figure with high DPI
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return save_path

def visualize_season_predictions(season_predictions, save_path='2025_season_predictions.png'):
    """
    Visualize the season predictions
    
    Args:
        season_predictions (DataFrame): DataFrame with Circuit, Driver, Team columns
        save_path (str): Path to save the visualization
    """
    # Set up the fastf1 plotting theme
    fastf1.plotting.setup_mpl(mpl_timedelta_support=False, misc_mpl_mods=False)
    
    # Get team colors
    team_colors = {team: get_team_color(team) for team in season_predictions['Team'].unique()}

    # Create figure
    fig, ax = plt.subplots(figsize=(12, 10))
    plt.style.use('dark_background')
    
    # Count wins by driver
    driver_wins = season_predictions['Driver'].value_counts()
    
    # Create a DataFrame for plotting
    plot_data = pd.DataFrame({
        'Driver': driver_wins.index,
        'Wins': driver_wins.values
    })
    
    # Add team information
    plot_data = plot_data.merge(
        season_predictions[['Driver', 'Team']].drop_duplicates(),
        on='Driver'
    )
    
    # Sort by number of wins
    plot_data = plot_data.sort_values('Wins', ascending=False)
    
    # Create horizontal bar chart with team colors
    bars = ax.barh(
        plot_data['Driver'],
        plot_data['Wins'],
        color=[team_colors[team] for team in plot_data['Team']],
        height=0.7
    )
    
    # Add win count labels
    for i, bar in enumerate(bars):
        ax.text(
            bar.get_width() + 0.1,
            bar.get_y() + bar.get_height()/2,
            f"{int(bar.get_width())}",
            va='center',
            fontweight='bold'
        )
    
    # Add team indicator next to driver name
    for i, (_, row) in enumerate(plot_data.iterrows()):
        y_pos = i
        ax.text(
            -0.3,
            y_pos,
            f"{row['Team']}",
            ha='right',
            va='center',
            color=team_colors[row['Team']],
            fontsize=8,
            alpha=0.7
        )
    
    # Adjust plot styling
    ax.set_xlabel('Predicted Race Wins')
    ax.set_title('2025 F1 Season - Predicted Race Wins by Driver')
    ax.grid(axis='x', linestyle='--', alpha=0.3)
    
    # Save the figure
    plt.tight_layout()
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return save_path