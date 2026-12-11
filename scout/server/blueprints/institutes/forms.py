# -*- coding: utf-8 -*-
from re import IGNORECASE

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DecimalField,
    Field,
    IntegerField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    validators,
)
from wtforms.widgets import PasswordInput, TextInput

from scout.constants import (
    ANALYSIS_TYPES,
    DISMISS_VARIANT_OPTIONS,
    FEATURE_TYPES,
    GENETIC_MODELS,
    PHENOTYPE_GROUPS,
    SO_TERMS,
)
from scout.constants.disease_parsing import DISEASE_INHERITANCE_TERMS_MAPPER
from scout.models.case import STATUS
from scout.server.blueprints.variants.forms import BetterDecimalField

ANALYSIS_CHOICES = [(t, t.upper()) for t in ANALYSIS_TYPES]
CATEGORY_CHOICES = [("snv", "SNV"), ("sv", "SV")]
FUNC_ANNOTATIONS = [(term, term.replace("_", " ")) for term in SO_TERMS]
REGION_ANNOTATIONS = [(term, term.replace("_", " ")) for term in FEATURE_TYPES]
DISMISS_VARIANT_CHOICES = [
    (str(key), value["label"]) for key, value in DISMISS_VARIANT_OPTIONS.items()
]


class NonValidatingSelectField(SelectField):
    """Necessary to skip validation of dynamic selects in form"""

    def pre_validate(self, form):
        pass


class NonValidatingSelectMultipleField(SelectMultipleField):
    """Necessary to skip validation of dynamic multiple selects in form"""

    def pre_validate(self, form):
        pass


class InstituteForm(FlaskForm):
    """Institute-specific settings"""

    hpo_tuples = []
    for key in PHENOTYPE_GROUPS.keys():
        option_name = " ".join(
            [
                key,
                ",",
                PHENOTYPE_GROUPS[key]["name"],
                "(",
                PHENOTYPE_GROUPS[key]["abbr"],
                ")",
            ]
        )
        hpo_tuples.append((option_name, option_name))

    display_name = StringField(
        "Institute display name",
        validators=[validators.InputRequired(), validators.Length(min=2, max=100)],
    )
    sanger_emails = NonValidatingSelectMultipleField(
        "Sanger recipients", validators=[validators.Optional()]
    )
    coverage_cutoff = IntegerField(
        "Coverage cutoff",
        validators=[validators.Optional(), validators.NumberRange(min=1)],
    )
    frequency_cutoff = DecimalField(
        "Frequency cutoff",
        validators=[
            validators.Optional(),
            validators.NumberRange(min=0, message="Number must be positive"),
        ],
    )

    pheno_group = StringField("New phenotype group", validators=[validators.Optional()])
    pheno_abbrev = StringField("Abbreviation", validators=[validators.Optional()])

    gene_panels = NonValidatingSelectMultipleField(
        "Gene panels available for variants filtering",
        validators=[validators.Optional()],
    )

    gene_panels_matching = NonValidatingSelectMultipleField(
        "Gene panels available for other variants matching (managed and causatives variants)",
        validators=[validators.Optional()],
    )

    pheno_groups = NonValidatingSelectMultipleField("Custom phenotype groups", choices=hpo_tuples)
    cohorts = NonValidatingSelectMultipleField(
        "Available patient cohorts", validators=[validators.Optional()]
    )

    institutes = NonValidatingSelectMultipleField("Institutes to share cases with", choices=[])

    loqusdb_id = NonValidatingSelectField("LoqusDB id", choices=[])

    variant_dismiss_tags = NonValidatingSelectMultipleField(
        "Dismiss variant tags present on pages",
        choices=DISMISS_VARIANT_CHOICES,
        validators=[validators.Optional()],
    )

    alamut_key = StringField("Alamut API key", validators=[validators.Optional()])

    alamut_institution = StringField("Alamut Institution ID", validators=[validators.Optional()])

    check_show_all_vars = BooleanField("Preselect 'Include variants only present in unaffected'")

    variant_library = BooleanField("Link variants to Variant Library")

    soft_filters = NonValidatingSelectMultipleField(
        "Default soft filters", validators=[validators.Optional()]
    )

    clinvar_key = StringField("API key", widget=PasswordInput(hide_value=False))

    clinvar_emails = NonValidatingSelectMultipleField(
        "ClinVar submitters",
        validators=[
            validators.Optional(),
        ],
        choices=[],
    )

    show_all_cases_status = NonValidatingSelectMultipleField(
        "Always display all cases from the following categories",
        choices=[(status, status) for status in STATUS],
    )

    submit_btn = SubmitField("Save settings")


class BeaconDatasetForm(FlaskForm):
    """A form that allows admins to create a new Beacon dataset for the institute with a controlled dictionary"""

    beacon_dataset = NonValidatingSelectField("Select dataset to be created")
    beacon_submit_btn = SubmitField("Create dataset")


# make a base class or other utility with this instead..
class TagListField(Field):
    widget = TextInput()

    def _value(self):
        if self.data:
            return ", ".join(self.data)

        return ""

    def process_formdata(self, valuelist):
        if valuelist:
            self.data = [x.strip() for x in valuelist[0].split(",") if x.strip()]
        else:
            self.data = []


def hgnc_symbol_or_simple_id(form, field):
    if not form.hgnc_symbols.data and not form.simple_id.data:
        raise validators.ValidationError(
            "Either HGNC gene symbols or a simple variant ID is required"
        )


class GeneVariantFiltersForm(FlaskForm):
    """Base FiltersForm for SNVs"""

    # conflict with VariantFiltersForm: make polymorphic
    variant_type = SelectMultipleField(choices=[("clinical", "clinical"), ("research", "research")])

    # shared with VariantFiltersForm
    hgnc_symbols = TagListField(
        "HGNC Symbols (comma-separated, case sensitive)",
        validators=[validators.Optional(), hgnc_symbol_or_simple_id],
    )

    region_annotations = SelectMultipleField(choices=REGION_ANNOTATIONS)
    functional_annotations = SelectMultipleField(choices=FUNC_ANNOTATIONS)
    genetic_models = SelectMultipleField(choices=GENETIC_MODELS)
    omim_genetic_models = SelectMultipleField(
        label="OMIM Genetic Models",
        choices=[(code, term) for term, code in DISEASE_INHERITANCE_TERMS_MAPPER.items()],
    )

    cadd_score = BetterDecimalField("CADD", validators=[validators.Optional()])
    cadd_inclusive = BooleanField("CADD inclusive")
    revel = BetterDecimalField("REVEL", validators=[validators.Optional()])

    gnomad_frequency = BetterDecimalField("gnomadAF", validators=[validators.Optional()])
    local_obs_old = IntegerField("Local obs. (archive)", validators=[validators.Optional()])

    # shared with CancerFiltersForm
    local_obs_cancer_somatic_old = IntegerField(
        "Local somatic obs. (archive)", validators=[validators.Optional()]
    )

    local_obs_cancer_somatic_panel_old = IntegerField(
        "Local somatic panel obs. (archive)", validators=[validators.Optional()]
    )
    local_obs_cancer_germline_old = IntegerField(
        "Local germline obs. (archive)", validators=[validators.Optional()]
    )
    local_obs_cancer_germline_panel_old = IntegerField(
        "Local germline panel obs. (archive)", validators=[validators.Optional()]
    )

    # shared with FiltersForm
    spliceai_score = BetterDecimalField(
        "SpliceAI",
        validators=[
            validators.Optional(),
            validators.NumberRange(min=0, max=1, message="SpliceAI score must be between 0 and 1."),
        ],
    )

    # shared with CaseFiltersForm
    institute = SelectMultipleField(choices=[])
    phenotype_terms = TagListField("HPO terms (comma-separated)")
    phenotype_groups = TagListField("Phenotype groups")
    similar_case = TagListField("Phenotypically similar case")
    cohorts = TagListField("Cohorts")

    # specific to GeneVariants
    simple_id = StringField(
        "Simple ID",
        [
            validators.Optional(),
            hgnc_symbol_or_simple_id,
            validators.Length(min=8),
            validators.Regexp(
                r"^(?:[1-9]|1[0-9]|2[0-2]|X|Y|MT)[-_][0-9]+[-_][ATGCN]+[-_][ATGCN]+$",
                IGNORECASE,
                message="Use format CHR-POS-REF-ALT or CHR_POS_REF_ALT, e.g. 1-2345-A-C",
            ),
        ],
    )
    category = SelectMultipleField(choices=CATEGORY_CHOICES)
    rank_score = IntegerField(
        default=15,
        validators=[
            validators.Optional(),
            validators.NumberRange(
                min=5, message="Searching for rank score <5 is prohibitively slow."
            ),
        ],
    )
    # actions (partly shared)
    filter_variants = SubmitField(label="Filter variants")
    filter_export_variants = SubmitField(label="Filter and export variants")


class CaseFilterForm(FlaskForm):
    """Takes care of cases filtering on cases page"""

    analysis_type = SelectMultipleField(
        "Type of analysis", choices=ANALYSIS_CHOICES, default=[x for x, _ in ANALYSIS_CHOICES]
    )
    case = StringField("Case or Individual name", [validators.Optional()])
    exact_pheno = StringField("HPO terms, comma-separated", [validators.Optional()])
    exact_dia = StringField("Disease terms, comma-separated", [validators.Optional()])
    synopsis = StringField("Synopsis", [validators.Optional()])
    panel = StringField("Gene panel name", [validators.Optional()])
    status = StringField("Case status", [validators.Optional()])
    tags = StringField("Case tag", [validators.Optional()])
    track = StringField("Case track", [validators.Optional()])
    pheno_group = StringField("Phenotype group", [validators.Optional()])
    cohort = StringField("Cohort", [validators.Optional()])
    similar_case = StringField("Similar case", [validators.Optional()])
    similar_pheno = StringField("Similar phenotype", [validators.Optional()])
    pinned = StringField("Pinned gene", [validators.Optional()])
    causative = StringField("Causative gene", [validators.Optional()])
    user = StringField("Assigned user", [validators.Optional()])
    search_limit = IntegerField("Limit", [validators.Optional()], default=100)
    advanced_search = BooleanField("Advanced search options")
    skip_assigned = BooleanField("Hide assigned")
    is_research = BooleanField("Research only")
    clinvar_submitted = BooleanField("Has ClinVar submissions")
    has_rna = BooleanField("Has RNA-seq data")
    has_me = BooleanField("Has methylation data")
    validation_ordered = BooleanField("Validation pending")
    search = SubmitField(label="Search")
    export = SubmitField(label="Filter and export")
