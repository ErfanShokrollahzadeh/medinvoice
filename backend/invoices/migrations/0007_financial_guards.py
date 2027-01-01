from django.db import migrations


def install(apps, editor):
    if editor.connection.vendor == "postgresql":
        for table in ("invoices_payment", "invoices_reimbursement"):
            editor.execute(f"""CREATE TRIGGER immutable_finance BEFORE UPDATE OR DELETE ON {table}
                               FOR EACH ROW EXECUTE FUNCTION medinvoice_guard_history()""")


def uninstall(apps, editor):
    if editor.connection.vendor == "postgresql":
        for table in ("invoices_payment", "invoices_reimbursement"):
            editor.execute(f"DROP TRIGGER immutable_finance ON {table}")


class Migration(migrations.Migration):
    dependencies = [("invoices", "0006_finance")]
    operations = [migrations.RunPython(install, uninstall)]
