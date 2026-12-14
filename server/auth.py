"""Member 2: the HTTP endpoints. They read the request, call db.py and reply."""
from starlette.responses import JSONResponse
from starlette.routing import Route

try:
    from . import db  # when imported as server.auth
except ImportError:
    import db  # when run from inside the server folder

# Errors that mean "the phone sent something wrong".
BAD_INPUT = (ValueError, KeyError, TypeError, AttributeError)


def error(text, code):
    return JSONResponse({"error": text}, status_code=code)


def current_user(request):
    """The phone sends the header  Authorization: Bearer <token>"""
    token = request.headers.get("authorization", "").replace("Bearer ", "")
    return db.get_user_from_token(token)


async def register(request):
    try:
        data = await request.json()
        user_id = db.register_user(data["username"], data["password"])
    except BAD_INPUT as e:
        return error(str(e), 400)
    return JSONResponse({"user_id": user_id})


async def login(request):
    try:
        data = await request.json()
        token = db.login(data["username"], data["password"])
    except BAD_INPUT as e:
        return error(str(e), 401)
    return JSONResponse({"token": token, "user_id": db.get_user_from_token(token)})


async def users(request):
    if current_user(request) is None:
        return error("please log in", 401)
    return JSONResponse({"users": db.list_users()})


async def groups(request):
    """GET lists my groups. POST creates a new group."""
    me = current_user(request)
    if me is None:
        return error("please log in", 401)
    if request.method == "GET":
        groups = db.list_groups_for(me)
        for group in groups:                      # also send who is in each group
            group["members"] = db.get_group_members(group["id"])
        return JSONResponse({"groups": groups})
    try:
        data = await request.json()
        members = [me] + data["member_ids"]  # the creator is a member too
        group_id = db.create_group(data["name"], members)
    except BAD_INPUT as e:
        return error(str(e), 400)
    return JSONResponse({"group_id": group_id})


routes = [
    Route("/api/register", register, methods=["POST"]),
    Route("/api/login", login, methods=["POST"]),
    Route("/api/users", users, methods=["GET"]),
    Route("/api/groups", groups, methods=["GET", "POST"]),
]