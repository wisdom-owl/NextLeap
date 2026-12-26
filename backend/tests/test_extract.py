import pymupdf
import pymupdf4llm
import pytest

from backend.profile.extract import ExtractionError, extract_pdf, main

URL = "https://example.com/asha"


@pytest.fixture
def make_pdf(tmp_path):
    def _make(text="Asha Rao\nPython developer, 3,900 sensors", link=False, **save):
        path = tmp_path / "resume.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text)
            else:
                page.draw_rect(pymupdf.Rect(72, 72, 300, 300), fill=(0, 0, 0))
            if link:
                page.insert_text((72, 200), "Portfolio")
                page.insert_link(
                    {
                        "kind": pymupdf.LINK_URI,
                        "from": pymupdf.Rect(72, 188, 125, 204),
                        "uri": URL,
                    }
                )
            doc.save(path, **save)
        return path

    return _make


def test_extracts_text(make_pdf):
    markdown = extract_pdf(make_pdf())
    assert "Asha Rao" in markdown
    assert "3,900 sensors" in markdown


def test_keeps_link_url_once(make_pdf):
    assert extract_pdf(make_pdf(link=True)).count(URL) == 1


def test_adds_links_the_converter_dropped(make_pdf, monkeypatch):
    monkeypatch.setattr(pymupdf4llm, "to_markdown", lambda *a, **k: "Portfolio")
    assert extract_pdf(make_pdf(link=True)) == f"Portfolio\n\n## Links\n\n- {URL}\n"


def test_keeps_link_that_is_the_start_of_another(make_pdf, monkeypatch):
    converted = f"[Project]({URL}/project)"
    monkeypatch.setattr(pymupdf4llm, "to_markdown", lambda *a, **k: converted)
    assert extract_pdf(make_pdf(link=True)).endswith(f"## Links\n\n- {URL}\n")


def test_missing_file(tmp_path):
    with pytest.raises(ExtractionError, match="not found"):
        extract_pdf(tmp_path / "nope.pdf")


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("empty.pdf", b""),
        ("fake.pdf", b"just some text"),
        ("notes.txt", b"just some text"),
    ],
)
def test_not_a_pdf(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content)
    with pytest.raises(ExtractionError, match="not a readable PDF"):
        extract_pdf(path)


def test_password_protected(make_pdf):
    path = make_pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(ExtractionError, match="password-protected"):
        extract_pdf(path)


def test_no_readable_text(make_pdf):
    with pytest.raises(ExtractionError, match="no readable text"):
        extract_pdf(make_pdf(text=""))


def test_command_saves_markdown(make_pdf, tmp_path, capsys):
    output = tmp_path / "out" / "resume.md"
    assert main([str(make_pdf()), "-o", str(output)]) == 0
    assert "Asha Rao" in output.read_text(encoding="utf-8")
    assert str(output) in capsys.readouterr().out


def test_command_reports_errors(tmp_path, capsys):
    output = tmp_path / "resume.md"
    assert main([str(tmp_path / "nope.pdf"), "-o", str(output)]) == 1
    assert "File not found" in capsys.readouterr().err
    assert not output.exists()
