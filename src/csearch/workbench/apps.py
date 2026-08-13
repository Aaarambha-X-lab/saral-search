from django.apps import AppConfig


class WorkbenchConfig(AppConfig):
    """`label` is set explicitly because the app's dotted path is
    `csearch.workbench`, and Django would otherwise derive the label `workbench`
    from the last component anyway -- stating it means a future rename of the
    package cannot silently change migration table names."""

    name = "csearch.workbench"
    label = "workbench"
    verbose_name = "Merchandiser workbench"
