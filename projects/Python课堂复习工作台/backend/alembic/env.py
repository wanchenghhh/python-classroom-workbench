from alembic import context

from app import models

context.configure(connection=context.config.attributes["connection"], target_metadata=models.Base.metadata)
with context.begin_transaction():
    context.run_migrations()
