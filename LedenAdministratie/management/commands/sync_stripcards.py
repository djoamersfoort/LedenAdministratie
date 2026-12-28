from datetime import date

import requests
from django.core.management.base import BaseCommand
from django.utils import timezone

from LedenAdministratie.models import Member, Stripcard, Note


class Command(BaseCommand):
    def handle(self, *args, **options):
        cards_to_delete: list[Stripcard] = []
        expired_members: dict[int, tuple[Member, date]] = {}
        # Sync stripcard 'used' column with aanmelden app
        for stripcard in Stripcard.objects.filter(member__pending=False):
            if timezone.now().date() > stripcard.expiration_date:
                # This card has expired -> delete
                cards_to_delete.append(stripcard)
                member = stripcard.member
                if member.pk not in expired_members:
                    expired_members[member.pk] = (member, stripcard.expiration_date)
                else:
                    old_member, expiration_date = expired_members[member.pk]
                    expired_members[member.pk] = (
                        old_member,
                        max(expiration_date, stripcard.expiration_date),
                    )
                continue

            if stripcard.count == stripcard.used:
                # This card is full -> skip
                continue

            userid = f"idp-{stripcard.member.user.pk}"
            issue_date = stripcard.issue_date
            url = (
                f"https://aanmelden.djoamersfoort.nl/api/v1/present_since_date/"
                f"{userid}/{issue_date.year}/{issue_date.month}/{issue_date.day}"
            )
            # Get the number of presences since stripcard issue date
            try:
                count = requests.get(url, timeout=20).json()["count"]
            except (IOError, ConnectionError) as ex:
                self.stdout.write(
                    self.style.ERROR(f"Error querying aanmelden service: {ex}")
                )
                continue
            self.stdout.write(self.style.SUCCESS(f"Calling: {url}, Returned {count}"))
            if count > stripcard.count:
                # Stripcard if full -> there should be a new one with free slots
                stripcard.used = stripcard.count
            else:
                stripcard.used = count
            stripcard.save()

        # Remove expired stripcards
        for stripcard in cards_to_delete:
            self.stdout.write(
                self.style.SUCCESS(f"Deleting expired stripcard: {stripcard}")
            )
            Note.objects.create(
                text=f"Deleting expired stripcard: {stripcard}, slots used/total: {stripcard.count}/{stripcard.used}",
                member=stripcard.member,
                username="System",
                done=True,
            )
            stripcard.delete()

        # Set member end date when no active stripcards remain
        for member, expiration_date in expired_members.values():
            if (
                member.is_stripcard()
                and not member.stripcards.filter(
                    expiration_date__gte=timezone.now().date()
                ).exists()
            ):
                member.afmeld_datum = expiration_date
                member.save(update_fields=["afmeld_datum"])
