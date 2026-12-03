"""Menu E-Vigilis dans la barre de navigation."""
from tests.test_web import _csrf, _login, app  # noqa: F401  (fixture)


def test_menu_evigilis(app):  # noqa: F811
    c = app.test_client()
    tok = _csrf(c.get("/installation").get_data(as_text=True))
    c.post("/installation", data={"csrf": tok, "nom": "Admin", "username": "admin", "password": "Secret123", "password2": "Secret123"})
    _login(c, "admin", "Secret123")
    html = c.get("/").get_data(as_text=True)
    assert "e-vigilis.37-27-154-249.sslip.io" in html
    assert ">E-Vigilis</a>" in html and 'target="_blank"' in html
