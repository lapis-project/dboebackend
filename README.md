[![Test](https://github.com/lapis-project/dboebackend/actions/workflows/test.yml/badge.svg)](https://github.com/lapis-project/dboebackend/actions/workflows/test.yml)
[![flake8 Lint](https://github.com/lapis-project/dboebackend/actions/workflows/lint.yml/badge.svg)](https://github.com/lapis-project/dboebackend/actions/workflows/lint.yml)
[![workflows starter](https://github.com/lapis-project/dboebackend/actions/workflows/starter.yaml/badge.svg)](https://github.com/lapis-project/dboebackend/actions/workflows/starter.yaml)

# dboebackend

REST-Service to expose, curate and enrich DBÖ-Belegzettel

## Technical setup

The application is implemented using Python, [Django](https://www.djangoproject.com/) and [Django Rest Framework](https://www.django-rest-framework.org/).
It stores the data in PostgreSQL database using PostgreSQL's native XML field to store TEI/XML modelled Belegzettel. See [sample_entries.xml](sample_entries.xml).

### install

The project uses [uv](https://docs.astral.sh/uv/).

- clone the repo
- create a PostgreSQL database `dboebackend`
- provide database credentials via env variabel, see [.env](.env)
- run the usual django-commands

```shell
uv run manage.py migrate
uv run manage.py runserver
```

## data import

### database

get a current db-dump from dboe-annotation production instance

```bash
pg_dump -d dboeannotation_prod -h localhost -p 5433 -U  dboeannotation_prod -c -f dboeannotation_prod_dump.sql
psql -U postgres -d dboeannotation_prod < dboeannotation_prod_dump.sql
```

rename dboeannotation_prod to dboebackend (as well as the schema)
apply migrations `uv run manage.py migrate`

### XML-Files

clone `https://github.com/lapis-project/dboe2arche`
adapt path in [belege/management/commands/import_xml_files.py](belege/management/commands/import_xml_files.py)
run `uv run manage.py import_xml_files`

### Import Belege

Iterate through XML files and create Belege objects for all `.//tei:entry` nodes. Since we deal with 2.4 Mio entries, this takes several hours on the server

```shell
uv run manage.py import
```

or to import only Belege from specific XML files, run

```shell
uv run manage.py import --starts_with dk4
```

#### Link Belege with facs

before this, maybe update the [facs.json](https://github.com/lapis-project/dboe2arche/blob/main/facs.json) by running [facs.py](https://github.com/lapis-project/dboe2arche/blob/main/src/facs.py)

```bash
uv run manage.py import_facs.py
```

### Import Siglen

To populate the siglen table run

```bash
uv run manage.py import_places
```

Next link Belege with Siglen by running

```bash
uv run manage.py link_places
```

or to link only Belege from specific XML files, run

```shell
uv run manage.py import --starts_with dk4
```

### Collection and Tags

This steps links Collection and Tag objects to Belege

```bash
uv run manage.py collection_migration
uv run manage.py tag_migration
```

This should basically it. Easy peasy.

## Opensearch

[this needs to be checked if this still works]

populates OpenSearch index (and dump data as json) (default batch-size is 5000)

```shell
uv run manage.py index
uv run manage.py index --batch-size 200
uv run manage.py index --batch-size 200 --dump
```

## implementation details

### XMLField

The project implements a custom [XMLField](belege/fields.py) to store valid XML data into PostgreSQL's XML Field. This ensures well formed XML snippets.

### custom properties for models fields

It is possible to declare custom properties to Django's model fields, e.g. like

```python
definition = models.TextField(
    blank=True, null=True, verbose_name="definition"
).set_extra(xpath="./tei:def", node_type="text")
```

## Docker

### building the image

```shell
docker build -t dboeannotation:latest .
```

### running the image

```shell
docker run -it --network="host" --rm --env-file .env dboeanntoation:latest
```

## Refresh Collation

```shell
psql -U postgres -d dboebackend
REINDEX DATABASE dboebackend;
ALTER DATABASE dboebackend REFRESH COLLATION VERSION;
```
