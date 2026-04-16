from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from dotenv import load_dotenv
import requests, os, json

from app.db import Base, engine, get_db
from app.city import City
from app.itinerary import Itinerary
import os
import json
from groq import Groq
import time
from groq import GroqError
import json, requests, time
from typing import Optional
from app.models.package import Package
from app.models.package_day import PackageDay
from app.models.package_highlight import PackageHighlight
from app.models.package_inclusion import PackageInclusion
from app.services.package_generator import generate_packages_for_city
from app.services.gemini_service import ask_gemini
from app.city import City
from app.services.package_generator import generate_packages_for_city
from app.db import Base, engine
from routers import bookings
from utils import auth
from routers.admin import router as admin_router
from pydantic import BaseModel, EmailStr
from models.contact import ContactLead
from app.routes.Flight import router as flight_router
from app.routes.plan_trip import router as trip_router



load_dotenv()

PEXELS_API_KEY = os.getenv("PEXELS_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    


app = FastAPI(title="Avigo API")



app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
DATABASE_URL = os.getenv("DATABASE_URL")

Base.metadata.create_all(bind=engine)

@app.get("/packages/search/{city_slug}")
def search_packages(city_slug: str, db: Session = Depends(get_db)):
    # This calls the generator we merged earlier
    result = generate_packages_for_city(db, city_slug)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result

app.include_router(flight_router)
app.include_router(trip_router)
app.include_router(auth.router)
app.include_router(bookings.router)
app.include_router(admin_router, prefix="/admin", tags=["Admin"])

TOP_40_INDIAN_CITIES = [
    "Delhi",
    "Mumbai",
    "Bengaluru",
    "Chennai",
    "Kolkata",
    "Hyderabad",
    "Pune",
    "Ahmedabad",
    "Jaipur",
    "Udaipur",
    "Jodhpur",
    "Agra",
    "Varanasi",
    "Lucknow",
    "Amritsar",
    "Chandigarh",
    "Shimla",
    "Manali",
    "Dehradun",
    "Rishikesh",
    "Haridwar",
    "Mussoorie",
    "Nainital",
    "Goa",
    "Panaji",
    "Kochi",
    "Munnar",
    "Alleppey",
    "Trivandrum",
    "Ooty",
    "Coimbatore",
    "Madurai",
    "Rameswaram",
    "Tirupati",
    "Vizag",
    "Bhubaneswar",
    "Puri",
    "Guwahati",
    "Shillong",
    "Gangtok"
]

class ContactSchema(BaseModel):
    name: str
    email: EmailStr
    message: str

def get_city_image(city: str):
    try:
        r = requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": PEXELS_API_KEY},
            params={"query": f"{city} city india", "per_page": 1},
            timeout=10,
        )
        data = r.json()
        if data.get("photos"):
            return data["photos"][0]["src"]["large"]
    except Exception:
        pass
    return None

def get_place_image(place: str):
    try:
        r = requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": PEXELS_API_KEY},
            params={"query": place + " tourist place", "per_page": 1},
            timeout=10,
        )
        data = r.json()
        if data.get("photos"):
            return data["photos"][0]["src"]["medium"]
    except Exception:
        pass
    return "https://images.unsplash.com/photo-1507525428034-b723cf961d3e"

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

def generate_city_ai_bundle(city: str) -> Optional[dict]:

    prompt = f"""
You are a travel data API.

Return ONLY valid JSON.
Do NOT write explanation.
Do NOT wrap in markdown.

City: {city}, India

FORMAT STRICTLY:

{{
  "description": "120 word tourism description",

  "top_attractions": [
    {{
      "name": "place name",
      "description": "40-60 word tourist friendly explanation",
      "avg_price_inr": 500
    }}
  ],

  "things_to_do": ["3-6 items"],

  "pricing": {{
    "budget": 1500,
    "midrange": 3000,
    "luxury": 7000
  }},

  "itinerary": {{
    "day_1": "morning to night plan",
    "day_2": "morning to night plan",
    "day_3": "morning to night plan"
  }}
}}
"""

    try:
        response = requests.post(
            GROQ_URL,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "llama-3.1-8b-instant",
                "messages": [
                    {"role": "system", "content": "You output only JSON."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.3,
            },
            timeout=60,
        )

        if response.status_code != 200:
            print("Groq error:", response.text)
            time.sleep(1)
            return None

        content = response.json()["choices"][0]["message"]["content"].strip()

        if content.startswith("```"):
            content = content.replace("```json", "").replace("```", "").strip()

        ai_data = json.loads(content)

        if "top_attractions" not in ai_data:
            raise ValueError("AI returned invalid structure")

        for a in ai_data["top_attractions"]:
            if "description" not in a or not a["description"]:
                raise ValueError("Attraction missing description")

        for place in ai_data["top_attractions"]:
            place["image"] = get_place_image(f"{place['name']} {city}")

        return ai_data

    except Exception as e:
        print("AI failed:", e)
        return None


def seed_all_cities():
    db = SessionLocal()
    created = 0
    missing = []

    for city_name in TOP_40_INDIAN_CITIES:
        slug = city_name.lower().replace(" ", "-")

        if db.query(City).filter(City.slug == slug).first():
            print(f"✅ {city_name} already exists")
            continue

        ai = generate_city_ai_bundle(city_name) or {
            "description": "Description not available",
            "top_attractions": [],
            "things_to_do": [],
            "pricing": {"budget": 0, "midrange": 0, "luxury": 0},
            "itinerary": {"day_1": "", "day_2": "", "day_3": ""}
        }

        try:
            city = City(
                name=city_name,
                slug=slug,
                description=ai["description"],
                top_attractions=ai["top_attractions"],
                things_to_do=ai["things_to_do"],
                pricing=ai["pricing"]
            )

            db.add(city)
            db.commit()
            db.refresh(city)

            itinerary = Itinerary(city_id=city.id, content=ai["itinerary"])
            db.add(itinerary)
            db.commit()

            created += 1
            print(f"🌟 {city_name} added successfully")

        except Exception as e:
            missing.append(city_name)
            print(f"❌ Failed to insert {city_name}: {e}")
            db.rollback()

    db.close()
    print(f"✅ Done. Cities added: {created}")
    if missing:
        print(f"⚠️ Cities failed: {missing}")

if __name__ == "__main__":
    seed_all_cities()

@app.get("/")
def root():
    return {"status": "Avigo backend running 🚀"}


@app.get("/explore/cities")
def explore_cities(db: Session = Depends(get_db)):
    cities = db.query(City).all()
    return {
        "popular": [
            {
                "name": c.name,
                "slug": c.slug,
                "image": get_city_image(c.name),
            }
            for c in cities
        ]
    }


@app.get("/explore/city/{slug}")
def get_city(slug: str, db: Session = Depends(get_db)):
    city = db.query(City).filter(City.slug == slug).first()
    if not city:
        raise HTTPException(status_code=404, detail="City not found")

    def get_place_image(place: str):
        try:
            r = requests.get(
                "https://api.pexels.com/v1/search",
                headers={"Authorization": PEXELS_API_KEY},
                params={"query": place + " tourist place", "per_page": 1},
                timeout=10,
            )
            data = r.json()
            if data.get("photos"):
                return data["photos"][0]["src"]["medium"]
        except:
            pass
        return "https://images.unsplash.com/photo-1507525428034-b723cf961d3e"

    attractions_with_images = [
        {
            "name": a["name"],
            "description": a.get("description", "No description available"),
            "avg_price_inr": a.get("avg_price_inr", 0),
            "image": get_place_image(a["name"]),
        }
        for a in city.top_attractions
    ]

    return {
        "name": city.name,
        "slug": city.slug,
        "description": city.description,
        "image": get_city_image(city.name),
        "top_attractions": attractions_with_images,
        "things_to_do": city.things_to_do,
        "pricing": city.pricing,
    }

@app.get("/city/{slug}/itinerary")
def get_itinerary(slug: str, db: Session = Depends(get_db)):
    city = db.query(City).filter(City.slug == slug).first()
    if not city:
        raise HTTPException(status_code=404, detail="City not found")

    itinerary = db.query(Itinerary).filter(Itinerary.city_id == city.id).first()

    content = itinerary.content if itinerary else None
    if isinstance(content, str):
        content = json.loads(content)

    return {"itinerary": content}



@app.post("/admin/city/{city_name}")
def create_city(city_name: str, db: Session = Depends(get_db)):
    slug = city_name.lower().replace(" ", "-")

    if db.query(City).filter(City.slug == slug).first():
        return {"message": "City already exists"}

    ai = generate_city_ai_bundle(city_name)

    if ai is None:
        ai = {
            "description": "Description not available",
            "top_attractions": [],
            "things_to_do": [],
            "pricing": {"budget": 0, "midrange": 0, "luxury": 0},
            "itinerary": {"day_1": "", "day_2": "", "day_3": ""}
        }

    city = City(
        name=city_name,
        slug=slug,
        description=ai["description"],
        top_attractions=ai["top_attractions"],  
        things_to_do=ai["things_to_do"],
        pricing=ai["pricing"],
    )

    db.add(city)
    db.commit()
    db.refresh(city)

    itinerary = Itinerary(
        city_id=city.id,
        content=ai["itinerary"],
    )
    db.add(itinerary)
    db.commit()

    return {"message": f"{city_name} created successfully"}


@app.post("/admin/seed-cities")
def seed_cities(db: Session = Depends(get_db)):
    created = 0

    for city_name in TOP_40_INDIAN_CITIES:
        slug = city_name.lower().replace(" ", "-")

        if db.query(City).filter(City.slug == slug).first():
            continue

        ai = generate_city_ai_bundle(city_name)

        if ai is None:
            print(f"❌ AI failed for {city_name}, skipping")
            continue

        city = City(
            name=city_name,
            slug=slug,
            description=ai["description"],
            top_attractions=ai["top_attractions"],
            things_to_do=ai["things_to_do"],
            pricing=ai["pricing"],
        )

        db.add(city)
        db.commit()
        db.refresh(city)

        itinerary = Itinerary(
            city_id=city.id,
            content=ai["itinerary"],  
        )

        db.add(itinerary)
        db.commit()

        created += 1

    return {"cities_added": created}

@app.get("/debug/cities")
def debug_cities(db: Session = Depends(get_db)):
    cities = db.query(City).all()
    return [{"id": c.id, "name": c.name, "slug": c.slug} for c in cities]

@app.post("/admin/force-repair")
def force_repair(db: Session = Depends(get_db)):
    repaired = 0

    cities = db.query(City).all()

    for city in cities:
        needs_fix = False

        if not city.top_attractions:
            needs_fix = True
        else:
            for a in city.top_attractions:
                if "description" not in a or not a.get("description"):
                    needs_fix = True
                    break

        if not needs_fix:
            continue

        print(f"♻️ Repairing attractions for {city.name}")

        ai = generate_city_ai_bundle(city.name)
        if not ai:
            print(f"❌ Failed again for {city.name}")
            continue

        city.description = ai["description"]
        city.top_attractions = ai["top_attractions"]
        city.things_to_do = ai["things_to_do"]
        city.pricing = ai["pricing"]

        itinerary = db.query(Itinerary).filter(Itinerary.city_id == city.id).first()
        if itinerary:
            itinerary.content = ai["itinerary"]
        else:
            db.add(Itinerary(city_id=city.id, content=ai["itinerary"]))

        db.commit()
        repaired += 1

    return {"repaired": repaired}

@app.post("/admin/generate/{slug}")
def generate_city_package(slug: str, db: Session = Depends(get_db)):
    return generate_packages_for_city(db, slug)


@app.get("/city/{slug}/package")
def get_city_package(slug: str, db: Session = Depends(get_db)):

    city = db.query(City).filter(City.slug == slug).first()
    if not city:
        return {"error": "City not found"}

    package = db.query(Package).filter(Package.city_id == city.id).first()
    if not package:
        return {"error": "Package not generated yet"}

    days = db.query(PackageDay).filter(PackageDay.package_id == package.id).all()
    highlights = db.query(PackageHighlight).filter(PackageHighlight.package_id == package.id).all()
    inclusions = db.query(PackageInclusion).filter(PackageInclusion.package_id == package.id).all()

    return {
        "city": city.name,
        "title": package.title,
        "about": package.about,
        "price": package.price_inr,
        "best_months": package.best_months,
        "highlights": [h.text for h in highlights],
        "inclusions": [i.text for i in inclusions],
        "days": [
            {
                "day": d.day_number,
                "title": d.title,
                "description": d.description
            } for d in days
        ]
    }

# @app.get("/packages/search/{city_slug}") # Add the slash here
# @app.get("/packages/search/{city_slug}/")
# def search_packages(city_slug: str, db: Session = Depends(get_db)):
#     result = generate_packages_for_city(db, city_slug)
#     return result


@app.get("/package/{slug}")
def get_package_by_slug(slug: str, db: Session = Depends(get_db)):
    package = db.query(Package).filter(Package.slug == slug).first()

    if not package:
        raise HTTPException(status_code=404, detail="Package not found")

    return {
        "id": package.id,
        "title": package.title,
        "about": package.about,
        "price_inr": package.price_inr,
        "theme": package.theme,
        "nights": package.nights,
        "days": package.days,
        "cover_image": package.cover_image,
        "highlights": [h.text for h in package.highlights],
        "inclusions": [i.text for i in package.inclusions],
        "itinerary": [
            {
                "day_number": d.day_number,
                "title": d.title,
                "description": d.description,
                "image": d.image
            }
            for d in package.itinerary_days
        ],
    }
@app.get("/admin/packages")
def get_all_packages(db: Session = Depends(get_db)):
    packages = db.query(Package).all()
    return packages
 
@app.post("/contact") 
async def handle_contact_form(data: ContactSchema, db: Session = Depends(get_db)):
    try:
        new_lead = ContactLead(
            name=data.name,
            email=data.email,
            message=data.message
        )
        db.add(new_lead)
        db.commit()
        db.refresh(new_lead)
        return {"status": "success"}
    except Exception as e:
        print(f"Error saving lead: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")
    
@app.get("/admin/leads")
def get_leads(db: Session = Depends(get_db)):
    return db.query(ContactLead).order_by(ContactLead.created_at.desc()).all()