After changing Python code, run Black and Pylint using the project environment before finishing:

```bash
./venv/bin/black --check LedenAdministratie
DJANGO_SETTINGS_MODULE=LedenAdministratie.settings ./venv/bin/pylint LedenAdministratie
```

Resolve new formatting or lint issues introduced by the changes before submitting.