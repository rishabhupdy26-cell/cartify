import logging
import os
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone
from django.utils.module_loading import import_string
from pydantic import BaseModel, Field, ValidationError, model_validator

from .metrics import money, percentage
from .reports import chart, dataset, group, table


logger = logging.getLogger(__name__)


class ForecastPoint(BaseModel):
    date: date
    actual: Decimal | None = Field(default=None, ge=0)
    prediction: Decimal | None = Field(default=None, ge=0)
    low: Decimal | None = Field(default=None, ge=0)
    high: Decimal | None = Field(default=None, ge=0)

    @model_validator(mode='after')
    def validate_interval(self):
        if self.prediction is not None and (
            self.low is None or self.high is None or not self.low <= self.prediction <= self.high
        ):
            raise ValueError('Predictions require an ordered uncertainty interval.')
        if self.actual is None and self.prediction is None:
            raise ValueError('A point needs observations or a forecast.')
        return self


class ForecastResult(BaseModel):
    points: list[ForecastPoint] = Field(min_length=1, max_length=400)
    model_name: str = Field(min_length=1, max_length=100)
    mae: Decimal = Field(ge=0)
    validation_periods: int = Field(ge=1)
    category_outlook: list[tuple[str, Decimal, Decimal, Decimal]] = Field(default_factory=list, max_length=100)
    shortages: list[tuple[str, int, str]] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def check_series(self):
        if len({p.date for p in self.points}) != len(self.points) or not any(p.prediction is not None for p in self.points):
            raise ValueError('A forecast requires unique dates and predicted values.')
        if any(not 0 <= low <= estimate <= high for _, estimate, low, high in self.category_outlook):
            raise ValueError('Invalid category range.')
        return self


def weekday_baseline(selection, units):
    """Roll forward one day at a time, using only prior weeks for each estimate."""
    yesterday = timezone.localdate() - timedelta(days=1)
    last = min(selection.last, yesterday)
    first = last - timedelta(days=41)
    if first < selection.first:
        return None
    history = [units.get(first + timedelta(days=i), 0) for i in range(42)]
    # Avoid presenting long gaps, brand-new ranges or a few isolated purchases as a trend.
    if not any(day <= first and count for day, count in units.items()):
        return None
    if any(sum(n > 0 for n in history[i:i+7]) < 2 for i in range(0, 42, 7)):
        return None
    points = []
    errors = []
    # Backtest the last two weeks. Project only when the selected data reaches yesterday.
    for i in range(28, 49 if last == yesterday else 42):
        samples = [history[i - offset] for offset in (7, 14, 21, 28)]
        estimate = Decimal(sum(samples)) / 4
        actual = history[i] if i < 42 else None
        if actual is not None:
            errors.append(abs(estimate - actual))
        points.append(ForecastPoint(date=first + timedelta(days=i), actual=actual,
                                    prediction=estimate, low=min(samples), high=max(samples)))
    return ForecastResult(points=points, model_name='Four-week weekday average',
                          mae=money(sum(errors) / len(errors)), validation_periods=len(errors))


def forecast_report(selection, daily_units=None):
    path = os.environ.get('CARTIFY_SALES_FORECAST_PROVIDER', '').strip()
    try:
        if path:
            source = import_string(path)(selection)
            if source is None:
                return group('Sales forecast', note='The configured provider has insufficient historical records for this selection.')
            forecast = ForecastResult.model_validate(source)
            note = 'The configured provider supplies the forecasts, uncertainty bounds and validation MAE.'
        else:
            forecast = weekday_baseline(selection, daily_units or {})
            if forecast is None:
                return group('Sales forecast', note=(
                    'There is no configured provider. The local estimate needs 42 complete days of sales history '
                    'with sales on at least two days each week. Try Last 90 days or broaden your filters.'))
            note = ('Each estimate uses the previous four matching weekdays. Bounds show the observed range of those '
                    'four days. The last 14 complete days are a rolling backtest using current delivery records. '
                    'Recent days may be incomplete while orders are in transit. '
                    + ('The next seven dates are estimates.' if forecast.points[-1].actual is None else
                       'This historical selection shows the backtest only.'))
    except (ImportError, OSError, TypeError, ValidationError, ValueError, RuntimeError):
        logger.warning('Cartify sales forecast provider returned unavailable or invalid data')
        return group('Sales forecast', note='A forecast could not be validated for this selection.')

    points = sorted(forecast.points, key=lambda point: point.date)
    paired = [p for p in points if p.actual is not None and p.prediction is not None]
    evaluation = [('Model', forecast.model_name), ('Validation MAE (units)', forecast.mae),
                  ('Historical validation periods', forecast.validation_periods)]
    if paired:
        absolute_error = sum(abs(p.actual - p.prediction) for p in paired)
        evaluation.append(('Weighted absolute percentage error on paired dates (%)',
                           percentage(absolute_error, sum(p.actual for p in paired))))
    tables = [
        table('Model evaluation', ['Measure', 'Value'], evaluation),
        table('Forecast with uncertainty', ['Date', 'Actual units', 'Predicted units', 'Lower bound', 'Upper bound'],
              [(point.date.isoformat(), point.actual, point.prediction, point.low, point.high) for point in points]),
    ]
    if forecast.category_outlook:
        tables.append(table('Category outlook', ['Category', 'Predicted units', 'Lower bound', 'Upper bound'], forecast.category_outlook))
    if forecast.shortages:
        tables.append(table('Demand and shortage recommendations', ['Product', 'Expected shortage units', 'Recommendation'], forecast.shortages))
    return group('Sales forecast', note=note, tables=tables, charts=[chart('Actual versus predicted sales', 'forecast', [point.date.isoformat() for point in points], [
        dataset('Actual units', [point.actual for point in points]), dataset('Predicted units', [point.prediction for point in points]),
        dataset('Lower bound', [point.low for point in points]), dataset('Upper bound', [point.high for point in points]),
    ])])
