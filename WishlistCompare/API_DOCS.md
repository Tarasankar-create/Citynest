# ❤️ Wishlist & Property Comparison Matrix API Documentation

The **WishlistCompare** module powers CityNest's user favorited/saved properties (`/wishlist`), Navbar counter badges (`❤️ 5`), and the 4-property side-by-side spec comparison matrix (`/properties/compare`) with shareable links.

---

## 1. Endpoints Overview

| Method | Endpoint | Auth Required | Description |
|---|---|---|---|
| `GET` | `/api/wishlist/` | Authenticated | List all saved properties for the logged-in user with sorting (`?sort=newest\|oldest\|price_low\|price_high`). |
| `POST` | `/api/wishlist/` | Authenticated | Add property to wishlist (`{ "listing_id": 1 }`). |
| `POST` | `/api/wishlist/toggle/<listing_id>/` | Authenticated | 1-Click toggle add/remove property from wishlist with real-time total counter. |
| `DELETE` | `/api/wishlist/<listing_id>/` | Authenticated | Remove single property from wishlist. |
| `GET` | `/api/compare/` | Public / Auth | Retrieve the active comparison matrix (up to 4 properties) with full specs and amenities. |
| `POST` | `/api/compare/` | Public / Auth | Add property to comparison matrix (max 4 allowed). |
| `DELETE` | `/api/compare/<listing_id>/` | Public / Auth | Remove a single property from comparison matrix. |
| `DELETE` | `/api/compare/` | Public / Auth | Clear all properties from comparison matrix. |
| `POST` | `/api/compare/share/` | Public / Auth | Generate a permanent public share UUID & URL. |
| `GET` | `/api/compare/shared/<share_uuid>/` | Public | Public view for shared property comparison matrix. |

---

## 2. Wishlist APIs

### 2.1 Get Saved Properties List
```http
GET /api/wishlist/?sort=newest
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
{
  "total_count": 2,
  "results": [
    {
      "id": 12,
      "listing_id": "CNAP0012",
      "title": "3 BHK Luxury Apartment in Patia",
      "image": "http://localhost:8000/media/listings/photos/patia_flat.jpg",
      "price": "₹85.00 L",
      "psf": "₹5,666/sq.ft",
      "badge": "FOR SALE",
      "bhk": "3 BHK",
      "sqft": 1500,
      "locality": "Patia",
      "city": "Bhubaneswar",
      "amenities": ["Swimming Pool", "Gym", "Power Backup", "24/7 Security"],
      "addedDate": "2026-09-09T10:30:00Z"
    }
  ]
}
```

---

### 2.2 Toggle Wishlist (1-Click Heart Button)
```http
POST /api/wishlist/toggle/12/
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
{
  "message": "3 BHK Luxury Apartment in Patia added to wishlist successfully!",
  "is_in_wishlist": true,
  "wishlist_count": 5
}
```

---

## 3. Property Comparison Matrix APIs

### 3.1 Get Comparison Matrix
```http
GET /api/compare/
```

#### Response (`200 OK`)
```json
{
  "id": 1,
  "share_uuid": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "share_url": "https://citynest-ohvg.onrender.com/properties/compare?share=3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "total_selected": 3,
  "max_allowed": 4,
  "properties": [
    {
      "id": 12,
      "listing_id": "CNAP0012",
      "title": "3 BHK Luxury Apartment in Patia",
      "image": "http://localhost:8000/media/listings/photos/patia.jpg",
      "price": "₹85.00 L",
      "psf": "₹5,666/sq.ft",
      "price_numeric": 8500000.0,
      "badge": "For Sale",
      "bhk": "3 BHK",
      "sqft": 1500,
      "locality": "Patia",
      "city": "Bhubaneswar",
      "furnish": "Semi-Furnished",
      "facing": "East",
      "agent": "Priya Sharma (CityNest Agent)",
      "age": "Ready to Move",
      "floor": "4 of 12 Floors",
      "amenities": ["Gym", "Swimming Pool", "Power Backup", "Lift", "Clubhouse"]
    },
    {
      "id": 15,
      "listing_id": "CNAP0015",
      "title": "3 BHK Premium Flat in Jaydev Vihar",
      "image": "http://localhost:8000/media/listings/photos/jaydev.jpg",
      "price": "₹92.00 L",
      "psf": "₹5,411/sq.ft",
      "price_numeric": 9200000.0,
      "badge": "For Sale",
      "bhk": "3 BHK",
      "sqft": 1700,
      "locality": "Jaydev Vihar",
      "city": "Bhubaneswar",
      "furnish": "Fully Furnished",
      "facing": "North-East",
      "agent": "Owner Direct",
      "age": "Under Construction",
      "floor": "7 of 14 Floors",
      "amenities": ["Gym", "24/7 Security", "Power Backup", "Lift"]
    }
  ],
  "updated_at": "2026-09-09T10:32:00Z"
}
```

---

### 3.2 Add Property to Comparison
```http
POST /api/compare/
Content-Type: application/json

{
  "listing_id": 18
}
```

#### Response (`201 Created`)
```json
{
  "message": "2 BHK Flat in Khandagiri added to comparison list.",
  "data": {
    "total_selected": 3,
    "max_allowed": 4,
    "properties": [...]
  }
}
```

---

### 3.3 Generate Shareable Comparison Link
```http
POST /api/compare/share/
```

#### Response (`200 OK`)
```json
{
  "message": "Share link generated successfully.",
  "share_uuid": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "share_url": "https://citynest-ohvg.onrender.com/properties/compare?share=3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "total_properties": 3
}
```

---

### 3.4 Public View of Shared Comparison Matrix
```http
GET /api/compare/shared/3fa85f64-5717-4562-b3fc-2c963f66afa6/
```

---

## 4. Automated Signals & Notifications

- 📉 **Price Drop Alerts (`pre_save` & `post_save`)**: When an owner/builder drops the listing price on `PropertyListing`, the system automatically identifies all users who saved that property in `Wishlist` and logs/dispatches a Price Drop Alert.
- 🔥 **Hot Listing Milestone Alerts (`post_save`)**: When a property reaches **5, 10, 25, or 50** wishlist saves, the property owner / builder / assigned agent is notified that their property is trending on CityNest.
