import math
from datetime import timedelta
from statistics import mean, median


def _baseline(points, future):
    return [points[-1][1] for _ in future]


def _trend(points, future):
    window = points[-60:]
    first = window[0][0]
    x = [(day - first).days for day, _ in window]
    y = [price for _, price in window]
    x_bar, y_bar = mean(x), mean(y)
    slope = sum((day - x_bar) * (price - y_bar) for day, price in zip(x, y)) / sum((day - x_bar) ** 2 for day in x)
    return [max(0.0, y_bar + slope * ((day - first).days - x_bar)) for day in future]


def estimate(daily_prices):
    """Backtest 7- and 30-day horizons on rolling historical cutoffs."""
    points = [(day, float(price)) for day, price in sorted(daily_prices.items())]
    if len(points) < 60 or (points[-1][0] - points[0][0]).days < 59:
        return None
    last_day, last_price = points[-1]
    actual = dict(points)
    models = {'Last observed price': _baseline, 'Recent linear trend': _trend}
    steps = {}
    for horizon in (7, 30):
        folds = [(points[:i], day + timedelta(days=horizon)) for i, (day, _) in enumerate(points)
                 if i >= 30 and day + timedelta(days=horizon) in actual]
        if len(folds) < 5:
            continue
        errors = {
            name: [abs(model(train, [target])[0] - actual[target]) for train, target in folds]
            for name, model in models.items()
        }
        champion = min(errors, key=lambda name: mean(errors[name]))
        residuals = sorted(errors[champion])
        uncertainty = residuals[math.ceil(len(residuals) * .9) - 1]
        uncertainty = max(uncertainty, median(price for _, price in points) * .01)
        future_day = last_day + timedelta(days=horizon)
        price = models[champion](points, [future_day])[0]
        steps[horizon] = {'date': future_day.isoformat(), 'price': round(price, 2),
                          'low': round(max(0, price - uncertainty), 2), 'high': round(price + uncertainty, 2),
                          'change': round(price - last_price, 2), 'model': champion, 'folds': len(folds),
                          'mae': round(mean(residuals), 2), 'baseline_mae': round(mean(errors['Last observed price']), 2)}
    if not steps:
        return None
    recommendation = 'Wait' if any(step['high'] < last_price for step in steps.values()) else (
        'Buy now' if all(step['low'] > last_price for step in steps.values()) else 'No clear timing advantage'
    )
    return {'steps': steps, 'recommendation': recommendation}
