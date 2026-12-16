from collections.abc import Callable
from datetime import datetime

from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import aliased

from app.core.auth_security import utc_now
from app.core.database import Database
from app.models import Donation, Organisation, Reservation
from app.schemas.home import DonorActivity, DonorHome, PickupActivity, RecipientHome
from app.services.donations import actionable_listing, membership_for
from app.services.organisations import active_actor, forbidden, not_found
from app.services.reservations import summary
from app.services.supply_demand import as_utc


class HomeService:
    def __init__(
        self,
        database: Database,
        *,
        demo_mode: bool,
        clock: Callable[[], datetime] = utc_now,
    ):
        self.database = database
        self.demo_mode = demo_mode
        self.clock = clock

    def summary(self, actor_id: str) -> DonorHome | RecipientHome:
        if not self.demo_mode:
            raise not_found()

        with self.database.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            actor = active_actor(session, actor_id)
            if actor.role not in {"DONOR", "RECIPIENT"}:
                raise forbidden()
            membership = membership_for(session, actor.id)
            if membership is None:
                raise forbidden()
            organisation = session.get(Organisation, membership.organisation_id)
            if organisation is None or organisation.type != actor.role:
                raise forbidden()

            server_time = as_utc(self.clock())
            now = server_time.replace(tzinfo=None)
            completed = Reservation.status == "COMPLETED"
            active = (Reservation.status == "ACTIVE") & (Reservation.expires_at > now)
            query = (
                select(
                    func.count(distinct(case((completed, Reservation.id)))),
                    func.count(case((active, Reservation.id))),
                )
                .join(Donation, Donation.id == Reservation.donation_id)
                .where(Donation.listing_kind == "SYNTHETIC")
            )
            donor = actor.role == "DONOR"
            scope = Donation.donor_org_id if donor else Reservation.recipient_org_id
            pickups, active_pickups = session.execute(
                query.where(scope == organisation.id)
            ).one()

            partner = aliased(Organisation)
            previews = (
                select(
                    Reservation,
                    Donation.food_items,
                    Donation.food_name,
                    Donation.category,
                    partner.name,
                )
                .join(Donation, Donation.id == Reservation.donation_id)
                .join(
                    partner,
                    partner.id
                    == (
                        Reservation.recipient_org_id if donor else Donation.donor_org_id
                    ),
                )
                .where(scope == organisation.id, Donation.listing_kind == "SYNTHETIC")
            )
            next_pickup = session.execute(
                previews.where(active)
                .order_by(Reservation.expires_at, Reservation.id)
                .limit(1)
            ).first()
            recent = session.execute(
                previews.where(completed)
                .order_by(Reservation.ended_at.desc(), Reservation.id)
                .limit(2)
            ).all()

            totals = {
                "confirmed_pickups": pickups,
                "server_time": server_time,
                "active_pickup": summary(*next_pickup, now) if next_pickup else None,
                "recent_handovers": [summary(*row, now) for row in recent],
            }
            if not donor:
                return RecipientHome(
                    **totals, activity=PickupActivity(active_pickups=active_pickups)
                )

            listings = session.scalar(
                select(func.count())
                .select_from(Donation)
                .where(
                    Donation.donor_org_id == organisation.id,
                    Donation.listing_kind == "SYNTHETIC",
                    actionable_listing(now),
                )
            )
            return DonorHome(
                **totals,
                activity=DonorActivity(
                    active_pickups=active_pickups, active_listings=listings
                ),
            )
