"""Homepage public projection; legacy products never expose private pricing."""
from api.modules.catalog.service import public_list


class HomepageManager:
    @staticmethod
    async def get_homepage_feed(db):
        products = public_list(db, size=20)
        # Ranking/personalization and search indexing belong to D-03/E-01.
        return {"featured": [], "flash_sales": [], "trending": [], "new_arrivals": products}
