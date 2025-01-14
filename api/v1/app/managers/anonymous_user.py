from ....supabase.supabase_client import supabase


class AnonymousManager:

    @staticmethod
    async def create_user():
        response = supabase.auth.sign_in_anonymously(
            {"options": {"data": {

            }}}
        )
        return response
