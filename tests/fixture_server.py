from test_connector import FakeIMAP, inbox
from server import make_server
make_server(inbox(FakeIMAP)).run(transport="stdio")
