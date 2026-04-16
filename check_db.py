from sqlalchemy import inspect
from app.db import engine  # your existing SQLAlchemy engine
from app.city import City
from sqlalchemy.orm import Session

# Print DB URL
print("DB URL:", engine.url)

# Inspect tables
inspector = inspect(engine)
print("Tables:", inspector.get_table_names())

# List all cities
db = Session(bind=engine)
cities = db.query(City).all()
print("Total cities in DB:", len(cities))
print([c.slug for c in cities])
db.close()
