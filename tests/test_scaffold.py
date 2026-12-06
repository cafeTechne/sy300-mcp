def test_about_reports_the_notes():
    from sy300_mcp.server import sy300_about
    fn = getattr(sy300_about, "fn", sy300_about)
    r = fn()
    assert r["unit"] and "gated writes" in r["status"] and r["notes"]
