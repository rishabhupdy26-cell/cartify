import logging
import os
from datetime import date
from decimal import Decimal

from django.utils.module_loading import import_string
from pydantic import BaseModel, Field, ValidationError, model_validator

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


def forecast_report(selection):
    path = os.environ.get('CARTIFY_SALES_FORECAST_PROVIDER', '')
    if not path:
        return group('Sales forecast', note='AI Sales Prediction has no configured provider. Forecast charts will appear when a validated model supplies them.')
    try:
        source = import_string(path)(selection)
        if source is None:
            return group('Sales forecast', note='The configured provider has insufficient historical records for this selection.')
        forecast = ForecastResult.model_validate(source)
    except (ImportError, TypeError, ValidationError, ValueError):
        logger.warning('Cartify sales forecast provider returned unavailable or invalid data')
        return group('Sales forecast', note='A forecast could not be validated for this selection.')

    points = sorted(forecast.points, key=lambda point: point.date)
    return group('Sales forecast', tables=[
        table('Model evaluation', ['Measure', 'Value'], [('Model', forecast.model_name),
              ('Validation MAE', forecast.mae), ('Historical validation periods', forecast.validation_periods)]),
        table('Forecast with uncertainty', ['Date', 'Actual units', 'Predicted units', 'Lower bound', 'Upper bound'],
              [(point.date.isoformat(), point.actual, point.prediction, point.low, point.high) for point in points]),
        table('Category outlook', ['Category', 'Predicted units', 'Lower bound', 'Upper bound'], forecast.category_outlook),
        table('Demand and shortage recommendations', ['Product', 'Expected shortage units', 'Recommendation'], forecast.shortages),
    ], charts=[chart('Actual versus predicted sales', 'forecast', [point.date.isoformat() for point in points], [
        dataset('Actual units', [point.actual for point in points]), dataset('Predicted units', [point.prediction for point in points]),
        dataset('Lower bound', [point.low for point in points]), dataset('Upper bound', [point.high for point in points]),
    ])])
