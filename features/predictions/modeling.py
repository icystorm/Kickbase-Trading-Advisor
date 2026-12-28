from sklearn.ensemble import HistGradientBoostingRegressor
import numpy as np


def train_model(X, y):
    """Train gradient boosting on the absolute error, which outliers cannot dominate.

    On the bundled data this beats the former random forest and needs a fraction
    of its time and memory, so it also runs on a Raspberry Pi.
    """

    model = HistGradientBoostingRegressor(
        loss="absolute_error",
        max_iter=600,
        learning_rate=0.05,
        max_leaf_nodes=63,
        min_samples_leaf=30,
        random_state=0,
    )
    return model.fit(X, y)


def evaluate_model(model, test_df, features, target):
    """Compare the model with reality and with the simple guess 'tomorrow changes like yesterday'."""

    y = test_df[target].to_numpy()
    pred = model.predict(test_df[features])
    moved = y != 0
    buy = pred > 5000

    return {
        "mae": float(np.abs(pred - y).mean()),
        "rmse": float(np.sqrt(((pred - y) ** 2).mean())),
        "baseline_mae": float(np.abs(test_df["mv_change_1d"] - y).mean()),
        # Unchanged values have no direction, so they do not count here
        "direction": float((np.sign(pred) == np.sign(y))[moved].mean() * 100),
        "buy_hit": float((y[buy] > 0).mean() * 100) if buy.any() else None,
        "from": test_df["date"].min().date().isoformat(),
        "to": test_df["date"].max().date().isoformat(),
    }
