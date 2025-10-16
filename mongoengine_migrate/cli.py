#!/usr/bin/env python3
import functools
import logging
import sys
from pathlib import Path
import click

import mongoengine_migrate.flags as flags
from mongoengine_migrate.exceptions import MongoengineMigrateError
from mongoengine_migrate.loader import MongoengineMigrate, import_module

mongoengine_migrate: MongoengineMigrate | None = None
log = logging.getLogger('mongoengine-migrate')


def setup_logger(log_level: str):
    fmt = logging.Formatter('[%(levelname)s] %(message)s')
    handler = logging.StreamHandler()
    handler.setFormatter(fmt)
    log.addHandler(handler)
    log.setLevel(log_level.upper())


def error_handler(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except MongoengineMigrateError as e:
            if log.level == logging.DEBUG:
                raise
            log.error('%s: %s (use `--log-level=debug` for details)', e.__class__.__name__, str(e))
            sys.exit(1)
    return wrapper


def cli_options(f):
    decorators = [
        click.option(
            "-u", "--uri",
            default='mongodb://localhost/mydb',
            envvar="MONGOENGINE_MIGRATE_URI",
            metavar="URI",
            help="MongoDB connection URI",
            show_default=True,
        ),
        click.option(
            "-d", "--directory",
            default=MongoengineMigrate.default_directory,
            envvar="MONGOENGINE_MIGRATE_DIRECTORY",
            metavar="DIR",
            help="Directory with migrations",
            show_default=True,
        ),
        click.option(
            "-c", "--collection",
            default=MongoengineMigrate.default_collection_name,
            envvar="MONGOENGINE_MIGRATE_COLLECTION",
            metavar="COLLECTION",
            help="Collection where schema and state are stored",
            show_default=True,
        ),
        click.option(
            "--mongo-version",
            envvar="MONGOENGINE_MIGRATE_MONGO_VERSION",
            metavar="MONGO_VERSION",
            help="Manually set MongoDB server version",
        ),
        click.option(
            "--log-level",
            type=click.Choice(['DEBUG', 'INFO', 'WARNING', 'ERROR'], case_sensitive=False),
            default='INFO',
            envvar="MONGOENGINE_MIGRATE_LOG_LEVEL",
            metavar='LOG_LEVEL',
            help="Logging verbosity level",
            show_default=True,
        ),
    ]
    for decorator in reversed(decorators):
        f = decorator(f)
    return f


def migration_options(f):
    decorators = [
        click.option('--dry-run', is_flag=True, help='Show queries without applying changes'),
        click.option('--schema-only', is_flag=True, help='Perform schema migration without DB changes'),
    ]
    for decorator in reversed(decorators):
        f = decorator(f)
    return f


@click.group()
@cli_options
@error_handler
def cli(uri, directory, collection, **kwargs):
    global mongoengine_migrate
    setup_logger(kwargs['log_level'])
    flags.mongo_version = kwargs.get('mongo_version')
    mongoengine_migrate = MongoengineMigrate(
        mongo_uri=uri,
        collection_name=collection,
        migrations_dir=directory
    )
    flags.database2 = mongoengine_migrate.db2


@click.command(short_help='Upgrade database to the given migration')
@click.argument('migration', required=True)
@migration_options
@error_handler
def upgrade(migration, dry_run, schema_only):
    flags.dry_run = dry_run
    flags.schema_only = schema_only
    mongoengine_migrate.upgrade(migration)


@click.command(short_help='Downgrade database to the given migration')
@click.argument('migration', required=True)
@migration_options
@error_handler
def downgrade(migration, dry_run, schema_only):
    flags.dry_run = dry_run
    flags.schema_only = schema_only
    mongoengine_migrate.downgrade(migration)


@click.command(short_help='Migrate database to the latest or given migration')
@click.argument('migration', required=False)
@migration_options
@error_handler
def migrate(migration, dry_run, schema_only):
    flags.dry_run = dry_run
    flags.schema_only = schema_only
    mongoengine_migrate.migrate(migration)


@click.command(short_help='Generate migration file based on all discovered mongoengine models')
@error_handler
def makemigrations():
    import os
    import importlib.util
    sys.path.append('.')  # Allow relative imports

    project_root = os.path.join(os.getcwd(), 'src')
    if not os.path.exists(project_root):
        log.error(f"Project path not found: {project_root}")
        sys.exit(1)

    model_modules = []
    for root, _, files in os.walk(project_root):
        for file in files:
            if file == "models.py":
                rel_path = os.path.relpath(os.path.join(root, file), os.getcwd())
                module_name = rel_path.replace(os.sep, ".").rsplit(".", 1)[0]
                model_modules.append(module_name)

    if not model_modules:
        log.error("No models.py files found under src/.")
        sys.exit(1)

    log.info(f"Found {len(model_modules)} model files:")
    for m in model_modules:
        log.info(f"  - {m}")

    for module_name in model_modules:
        try:
            log.info(f"Importing models from {module_name}")
            import_module(module_name)
        except Exception as e:
            log.error(f"Failed to import {module_name}: {e}")
            sys.exit(1)

    # Explicitly tell MongoengineMigrate to generate without expecting 'models'
    mongoengine_migrate.models_module = None
    mongoengine_migrate.makemigrations()


cli.add_command(upgrade)
cli.add_command(downgrade)
cli.add_command(migrate)
cli.add_command(makemigrations)


if __name__ == '__main__':
    cli()
