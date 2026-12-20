# FoodBridge architecture

FoodBridge is an Android app for posting surplus food, finding nearby donations, and confirming pickups. The app handles the interface. The backend manages access, discovery, reservations, and handovers.

```mermaid
flowchart TD
    A[Android app] -->|HTTPS| B[FastAPI]
    B --> C[(MySQL)]
    B --> D[Photon place search]
    A --> E[OpenFreeMap tiles]
```

| Part | Tools |
| --- | --- |
| Android app | React Native, Expo Router, TypeScript, and MapLibre |
| Backend | FastAPI, Pydantic, and SQLAlchemy |
| Data | MySQL with Alembic migrations |
| Hosting | Railway for the HTTPS API and private database |

## Inside the app

Expo Router shows the sign-in screens until the app has a valid session. The session provider uses the refresh token saved in Expo SecureStore to restore sign-in. Once signed in, donors see **Donations** and **History**, while recipients see **Browse** and **Pickups**.

Screens call a shared API client that sends the account's access token with protected requests. FastAPI validates the request, checks organisation access, and passes it to the relevant service. The service applies rules such as recipient approval and reservation expiry, then uses SQLAlchemy to read or update MySQL. Screens refresh their data when opened again and can show the last confirmed results if the connection drops.

MapLibre loads map tiles from OpenFreeMap. The app sends place searches to the backend, which queries Photon. For nearby discovery, the backend filters results by the saved location and selected radius. The app uses the same results for map markers and list cards.

## From listing to pickup

1. **Post.** The donor submits food items and a pickup deadline. The API saves the listing with the donor's current pickup location.
2. **Reserve.** An approved recipient selects a listing from the map or list. The API checks that it is still available and assigns the whole donation to one organisation. Discovery shows an approximate area, and the assigned recipient can see exact directions during the active reservation.
3. **Confirm.** The donor generates a pickup code, and the recipient enters it in the app. The API consumes the code, completes the reservation, and closes the donation in one database transaction. Both organisations see the completed pickup when their screens refresh.

[API reference](API.md) · [Database schema](DATABASE.md)
