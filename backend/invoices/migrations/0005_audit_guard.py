from django.db import migrations


def install(apps, editor):
    if editor.connection.vendor == "postgresql":
        editor.execute("""
            CREATE FUNCTION medinvoice_guard_history() RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'Audit history is append-only';
            END;
            $$ LANGUAGE plpgsql
        """)
        editor.execute("""
            CREATE TRIGGER medinvoice_history BEFORE UPDATE OR DELETE ON invoices_auditlog
            FOR EACH ROW EXECUTE FUNCTION medinvoice_guard_history()
        """)


def uninstall(apps, editor):
    if editor.connection.vendor == "postgresql":
        editor.execute("DROP TRIGGER medinvoice_history ON invoices_auditlog")
        editor.execute("DROP FUNCTION medinvoice_guard_history()")


class Migration(migrations.Migration):
    dependencies = [("invoices", "0004_workflow")]
    operations = [migrations.RunPython(install, uninstall)]
