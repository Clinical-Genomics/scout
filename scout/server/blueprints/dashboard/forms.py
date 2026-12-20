# -*- coding: utf-8 -*-
from wtforms import SelectField

from scout.server.blueprints.institutes.forms import CaseFilterForm

PERIOD_ALL = "all"
PERIOD_CHOICES = [
    (PERIOD_ALL, "All time"),
    ("1", "Last month"),
    ("3", "Last 3 months"),
    ("6", "Last 6 months"),
    ("12", "Last 12 months"),
    ("24", "Last 2 years"),
    ("60", "Last 5 years"),
]


class NonValidatingSelectField(SelectField):
    """Necessary to skip validation of dynamic selects in form"""

    def pre_validate(self, form):
        pass


class DashboardFilterForm(CaseFilterForm):
    """Takes care of cases filtering on dashboard page"""

    search_institute = NonValidatingSelectField("Institute", choices=[])
    search_period = SelectField("Time period", choices=PERIOD_CHOICES, default=PERIOD_ALL)
