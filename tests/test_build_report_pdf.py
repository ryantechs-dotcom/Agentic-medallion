"""build_report_pdf: the Markdown preparation (the pandoc and Chrome steps need those tools)."""
import pytest

import build_report_pdf as brp


def test_title_is_the_first_heading():
    title, _ = brp.prepare_markdown("# My Title\n\nA, B\nCourse\n\n## Body\n")
    assert title == "My Title"


def test_author_and_course_lines_get_a_hard_break_but_the_last_line_does_not():
    source = "# T\n\nRyan, Jack\nADSP 32018\n\n## Contents\n\ntext one\ntext two\n"
    _, text = brp.prepare_markdown(source)
    assert "Ryan, Jack  \nADSP 32018\n" in text
    assert "ADSP 32018  \n" not in text           # no break after the last line of the block
    assert "text one\ntext two" in text           # later paragraphs are untouched


def test_a_single_line_block_is_left_alone():
    _, text = brp.prepare_markdown("# T\n\nOnly authors\n\n## Body\n")
    assert "Only authors\n" in text and "Only authors  " not in text


def test_a_source_without_a_title_is_refused():
    with pytest.raises(ValueError):
        brp.prepare_markdown("## Not a title\n\ntext\n")


def test_chrome_comes_from_the_environment_when_it_exists(tmp_path, monkeypatch):
    fake = tmp_path / "chrome"
    fake.write_text("")
    monkeypatch.setenv("CHROME", str(fake))
    assert brp.find_chrome() == str(fake)


def test_chrome_is_found_at_the_default_windows_install(tmp_path, monkeypatch):
    fake = tmp_path / brp.CHROME_WINDOWS_SUFFIX
    fake.parent.mkdir(parents=True)
    fake.write_text("")
    monkeypatch.delenv("CHROME", raising=False)
    for root in brp.WINDOWS_INSTALL_ROOTS:
        monkeypatch.delenv(root, raising=False)
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    assert brp.find_chrome() == str(fake)
