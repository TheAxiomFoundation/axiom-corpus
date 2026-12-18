"""Tests for opt-in OCR orientation correction.

Pixel rotations compose exactly. An upright or undecided page takes the original
OCR path. For other pages the decision uses both confident word counts and word
locations. The generated PDFs check preservation of known tokens in those layouts.
Neither confidence nor spatial overlap proves that arbitrary text is correct.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import fitz
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

import axiom_corpus.corpus.documents as documents_module
from axiom_corpus.corpus.documents import (
    _ocr_pixmap_text,
    _rotate_pixmap_clockwise,
    _tesseract_page_turn,
    _TesseractRead,
    _turned_read_is_better,
)

# ---------------------------------------------------------------------------
# The page turn is an exact pixel permutation.


@st.composite
def pixmaps(draw):
    colorspace = draw(st.sampled_from([fitz.csGRAY, fitz.csRGB]))
    width = draw(st.integers(min_value=1, max_value=9))
    height = draw(st.integers(min_value=1, max_value=9))
    data = draw(st.binary(min_size=width * height * colorspace.n, max_size=width * height * colorspace.n))
    pixmap = fitz.Pixmap(colorspace, width, height, data, False)
    pixmap.set_dpi(draw(st.integers(72, 400)), draw(st.integers(72, 400)))
    return pixmap


def _pixel(pixmap, x: int, y: int) -> bytes:
    start = y * pixmap.stride + x * pixmap.n
    return pixmap.samples[start : start + pixmap.n]


@settings(max_examples=300, deadline=None)
@given(pixmaps(), st.sampled_from([90, 180, 270]))
def test_turn_moves_every_pixel_where_the_rotation_sends_it(pixmap, degrees):
    turned = _rotate_pixmap_clockwise(pixmap, degrees)
    width, height = pixmap.width, pixmap.height
    if degrees == 180:
        assert (turned.width, turned.height) == (width, height)
        assert (turned.xres, turned.yres) == (pixmap.xres, pixmap.yres)
    else:
        assert (turned.width, turned.height) == (height, width)
        assert (turned.xres, turned.yres) == (pixmap.yres, pixmap.xres)
    assert turned.n == pixmap.n and not turned.alpha
    assert turned.colorspace.name == pixmap.colorspace.name
    for y in range(turned.height):
        for x in range(turned.width):
            if degrees == 90:
                source = (y, height - 1 - x)
            elif degrees == 180:
                source = (width - 1 - x, height - 1 - y)
            else:
                source = (width - 1 - y, x)
            assert _pixel(turned, x, y) == _pixel(pixmap, *source)


@settings(max_examples=300, deadline=None)
@given(pixmaps(), st.sampled_from([90, 180, 270]), st.sampled_from([90, 180, 270]))
def test_turns_undo_and_compose(pixmap, first, second):
    once = _rotate_pixmap_clockwise(pixmap, first)
    back = _rotate_pixmap_clockwise(once, 360 - first)
    assert (back.width, back.height, back.samples) == (pixmap.width, pixmap.height, pixmap.samples)
    assert (back.xres, back.yres) == (pixmap.xres, pixmap.yres)
    total = (first + second) % 360
    twice = _rotate_pixmap_clockwise(once, second)
    expected = pixmap if total == 0 else _rotate_pixmap_clockwise(pixmap, total)
    assert (twice.width, twice.height, twice.samples) == (
        expected.width,
        expected.height,
        expected.samples,
    )


@pytest.mark.parametrize("degrees", [0, 45, 360, -90, "90"])
def test_turn_accepts_only_quarter_turns(degrees):
    pixmap = fitz.Pixmap(fitz.csGRAY, 2, 3, bytes(6), False)
    with pytest.raises(ValueError, match="90, 180 or 270"):
        _rotate_pixmap_clockwise(pixmap, degrees)


def test_turn_refuses_alpha():
    pixmap = fitz.Pixmap(fitz.csRGB, 2, 2, bytes(16), True)
    with pytest.raises(ValueError, match="alpha"):
        _rotate_pixmap_clockwise(pixmap, 90)


# ---------------------------------------------------------------------------
# Tesseract output parsing.

TSV_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def test_tsv_reads_only_words_with_text():
    tsv = "\n".join(
        [
            TSV_HEADER,
            "1\t1\t0\t0\t0\t0\t0\t0\t1700\t2200\t-1\t",
            "4\t1\t1\t1\t1\t0\t10\t10\t300\t40\t-1\t",
            "5\t1\t1\t1\t1\t1\t10\t10\t80\t40\t96.5\tApplicant",
            "5\t1\t1\t1\t1\t2\t95\t10\t80\t40\t12\t ",
            "5\t1\t1\t1\t1\t3\t180\t10\t80\t40\t40.25\tSpouse",
        ]
    )
    assert documents_module._tsv_words(tsv) == (
        ("Applicant", 96.5, (1, 1, 1, 1), (10, 10, 90, 50)),
        ("Spouse", 40.25, (1, 1, 1, 1), (180, 10, 260, 50)),
    )
    assert documents_module._tsv_words(TSV_HEADER) == ()
    assert documents_module._tsv_words("") == ()


def _completed(returncode: int, stdout: str = "", stderr: str = ""):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


OSD_TURN_90 = (
    "Page number: 0\nOrientation in degrees: 270\nRotate: 90\n"
    "Orientation confidence: 3.87\nScript: Latin\nScript confidence: 10.37\n"
)


DECLINED = _completed(1, "", "Too few characters. Skipping this page\nError during processing.\n")


def _osd(turn: int):
    return _completed(0, OSD_TURN_90.replace("Rotate: 90", f"Rotate: {turn}"))


def _scripted_run(monkeypatch, *results):
    commands = []
    answers = iter(results)

    def run(command, **kwargs):
        commands.append(command)
        return next(answers)

    monkeypatch.setattr(documents_module.subprocess, "run", run)
    return commands


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_page_turn_is_tesseracts_rotate(monkeypatch, tmp_path, turn):
    commands = _scripted_run(monkeypatch, _osd(turn))
    assert _tesseract_page_turn(tmp_path / "page.png") == turn
    assert commands == [["tesseract", str(tmp_path / "page.png"), "stdout", "--psm", "0"]]


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_a_declined_page_is_judged_again_from_fewer_characters(monkeypatch, tmp_path, turn):
    commands = _scripted_run(monkeypatch, DECLINED, _osd(turn))
    assert _tesseract_page_turn(tmp_path / "page.png") == turn
    assert commands[1] == [
        "tesseract", str(tmp_path / "page.png"), "stdout", "--psm", "0",
        "-c", "min_characters_to_try=10",
    ]


def test_page_turn_is_zero_when_tesseract_cannot_judge(monkeypatch, tmp_path):
    commands = _scripted_run(monkeypatch, DECLINED, DECLINED)
    assert _tesseract_page_turn(tmp_path / "page.png") == 0
    assert len(commands) == 2


@pytest.mark.parametrize(
    "result",
    [
        _completed(
            1,
            "",
            "Error opening data file /x/osd.traineddata\nFailed loading language 'osd'\n"
            "Tesseract couldn't load any languages!\nCould not initialize tesseract.\n",
        ),
        _completed(-9, stderr=DECLINED.stderr),
        _completed(2, stderr=DECLINED.stderr + "Fatal error\n"),
        _completed(1, stderr=DECLINED.stderr + "Fatal error\n"),
        _completed(1, stderr="Too few characters. Skipping this page\n"),
        _completed(1, stdout=DECLINED.stderr),
        _completed(1, stdout="Fatal error", stderr=DECLINED.stderr),
        _osd(45),
        _completed(0, "Page number: 0\n"),
        _completed(1, "", "Error during processing.\n"),
        _completed(1, OSD_TURN_90, "Error during processing.\n"),
    ],
)
@pytest.mark.parametrize("declined_first", [False, True])
def test_page_turn_fails_closed(monkeypatch, tmp_path, result, declined_first):
    _scripted_run(monkeypatch, *([DECLINED] if declined_first else []), result)
    with pytest.raises(RuntimeError, match="orientation detection"):
        _tesseract_page_turn(tmp_path / "page.png")


@given(st.integers().filter(lambda status: status != 1))
def test_only_exit_one_can_decline(status):
    with pytest.MonkeyPatch.context() as patch:
        _scripted_run(patch, _completed(status, stderr=DECLINED.stderr))
        with pytest.raises(RuntimeError, match="orientation detection"):
            documents_module._tesseract_osd_turn(Path("page.png"), min_characters=None)


def test_decline_can_repeat_the_sparse_page_line(monkeypatch, tmp_path):
    twice = "Too few characters. Skipping this page\n" + DECLINED.stderr
    _scripted_run(monkeypatch, _completed(1, stderr=twice), _osd(90))
    assert _tesseract_page_turn(tmp_path / "page.png") == 90


# ---------------------------------------------------------------------------
# Which read a page gets (a fake Tesseract records every command and image).


class FakeTesseract:
    """Stands in for the tesseract CLI. OSD answers ``osd`` in turn (None: declines); the
    ``stdout`` read prints ``reads[image name]``'s text; the ``txt tsv`` read writes that
    text and either recorded TSV rows or synthetic words at the given confidences."""

    def __init__(self, osd, reads: dict[str, tuple[str, tuple[float, ...] | list[str]]]):
        self.osd = list(osd) if isinstance(osd, (list, tuple)) else [osd, osd]
        self.reads = reads
        self.commands: list[list[str]] = []
        self.images: dict[str, bytes] = {}

    def __call__(self, command, **kwargs):
        self.commands.append(list(command))
        image = Path(command[1])
        self.images[image.name] = image.read_bytes()
        if "--psm" in command and command[command.index("--psm") + 1] == "0":
            answer = self.osd.pop(0)
            if answer is None:
                return DECLINED
            return _completed(0, answer)
        text, confidences = self.reads[image.name]
        if command[2] == "stdout":
            return _completed(0, text)
        assert command[-2:] == ["txt", "tsv"]
        base = Path(command[2])
        base.with_suffix(".txt").write_text(text, encoding="utf-8")
        if isinstance(confidences, list):
            rows = [TSV_HEADER, *confidences]
        else:
            # Synthetic confidence-only reads put every word at the centre pixel.
            pixmap = fitz.Pixmap(str(image))
            x, y = pixmap.width // 2, pixmap.height // 2
            rows = [TSV_HEADER] + [
                f"5\t1\t1\t1\t1\t{i}\t{x}\t{y}\t1\t1\t{c}\tword"
                for i, c in enumerate(confidences, 1)
            ]
        base.with_suffix(".tsv").write_text("\n".join(rows), encoding="utf-8")
        return _completed(0)

    def read_images(self):
        return [Path(c[1]).name for c in self.commands if c[-2:] == ["txt", "tsv"]]


def _page_pixmap():
    pixmap = fitz.Pixmap(fitz.csRGB, 7, 5, bytes(range(105)), False)
    pixmap.set_dpi(200, 200)
    return pixmap


def _confident(words: int, junk: int = 20) -> tuple[float, ...]:
    """Word confidences: ``words`` read at 95 and ``junk`` at 40."""
    return tuple([95.0] * words + [40.0] * junk)


UPRIGHT = {"ocr": True, "ocr_orientation": True}
GOOD = _confident(40)
BAD = _confident(2, junk=30)


def _read(monkeypatch, fake, extraction):
    monkeypatch.setattr(documents_module.subprocess, "run", fake)
    return _ocr_pixmap_text(_page_pixmap(), extraction=extraction)


@pytest.mark.parametrize("extraction", [{"ocr": True}, {"ocr": True, "ocr_orientation": False}])
def test_without_the_setting_the_page_is_read_once_as_rendered(monkeypatch, extraction):
    fake = FakeTesseract(OSD_TURN_90, {"page.png": ("as rendered\n", BAD)})
    assert _read(monkeypatch, fake, extraction) == "as rendered\n"
    assert [command[2:] for command in fake.commands] == [["stdout", "-l", "eng"]]


@pytest.mark.parametrize(
    "osd", [OSD_TURN_90.replace("Rotate: 90", "Rotate: 0"), [None, None], [None, OSD_TURN_90.replace("Rotate: 90", "Rotate: 0")]]
)
def test_an_upright_or_unjudged_page_gets_exactly_the_read_without_the_setting(monkeypatch, osd):
    extraction = {"ocr": True, "ocr_language": "deu", "ocr_psm": 6}
    off = FakeTesseract(osd, {"page.png": ("as rendered\n", BAD)})
    without = _read(monkeypatch, off, extraction)
    on = FakeTesseract(osd, {"page.png": ("as rendered\n", BAD)})
    assert _read(monkeypatch, on, {**extraction, "ocr_orientation": True}) == without == "as rendered\n"
    read_without = off.commands[0][2:]
    assert read_without == ["stdout", "-l", "deu", "--psm", "6"]
    assert on.commands[-1][2:] == read_without
    assert all(c[3:5] == ["--psm", "0"] for c in on.commands[:-1])
    assert on.images["page.png"] == off.images["page.png"] == _page_pixmap().tobytes("png")


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_a_turned_page_is_read_upright_when_that_reads_better(monkeypatch, turn):
    fake = FakeTesseract(
        OSD_TURN_90.replace("Rotate: 90", f"Rotate: {turn}"),
        {"page.png": ("upside down\n", BAD), f"turned-{turn}.png": ("upright\n", GOOD)},
    )
    assert _read(monkeypatch, fake, UPRIGHT) == "upright\n"
    turned = _rotate_pixmap_clockwise(_page_pixmap(), turn).tobytes("png")
    assert fake.images[f"turned-{turn}.png"] == turned
    assert fake.read_images() == ["page.png", f"turned-{turn}.png"]


def test_a_turn_that_does_not_read_better_is_not_kept(monkeypatch):
    fake = FakeTesseract(
        OSD_TURN_90.replace("Rotate: 90", "Rotate: 180"),
        {"page.png": ("as rendered\n", GOOD), "turned-180.png": ("turned\n", BAD)},
    )
    assert _read(monkeypatch, fake, UPRIGHT) == "as rendered\n"
    assert fake.read_images() == ["page.png", "turned-180.png"]


@pytest.mark.parametrize("turn", [90, 270])
def test_the_other_side_is_tried_when_detection_names_the_wrong_side(monkeypatch, turn):
    other = 360 - turn
    fake = FakeTesseract(
        OSD_TURN_90.replace("Rotate: 90", f"Rotate: {turn}"),
        {
            "page.png": ("upside down\n", _confident(26)),
            f"turned-{turn}.png": ("still upside down\n", _confident(25)),
            f"turned-{other}.png": ("upright\n", _confident(216)),
        },
    )
    assert _read(monkeypatch, fake, UPRIGHT) == "upright\n"
    assert fake.read_images() == ["page.png", f"turned-{turn}.png", f"turned-{other}.png"]


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_no_turn_wins_a_tie(monkeypatch, turn):
    reads = {"page.png": ("as rendered\n", _confident(60))}
    for candidate in (90, 180, 270):
        reads[f"turned-{candidate}.png"] = ("turned\n", _confident(60))
    fake = FakeTesseract(OSD_TURN_90.replace("Rotate: 90", f"Rotate: {turn}"), reads)
    assert _read(monkeypatch, fake, UPRIGHT) == "as rendered\n"


def test_two_upside_down_reads_do_not_tie(monkeypatch):
    fake = FakeTesseract(
        OSD_TURN_90.replace("Rotate: 90", "Rotate: 270"),
        {
            "page.png": ("upside down\n", _confident(18, junk=103)),
            "turned-270.png": ("upside down too\n", _confident(21, junk=100)),
            "turned-90.png": ("upright\n", _confident(88, junk=30)),
        },
    )
    assert _read(monkeypatch, fake, UPRIGHT) == "upright\n"
    assert fake.read_images() == ["page.png", "turned-270.png", "turned-90.png"]


RECORDED = json.loads(
    (Path(__file__).parent / "fixtures/ocr_orientation/recorded_reads.json").read_text()
)["pages"]

# The recorder's "turn" is an observation. Regenerating the TSV rows must
# never change which orientation the replay requires.
EXPECTED_TURNS = {
    # Six reviewed corrections.
    ("us-ut-cms-medicaid-state-plan-spa-ut-14-0004-mm-approval-document.pdf", 24): 90,
    ("us-ct-cms-medicaid-state-plan-spa-ct-12-009-approval-document.pdf", 6): 180,
    ("us-oh-cms-medicaid-state-plan-spa-oh-09-027-attachment.pdf", 48): 90,
    ("us-oh-cms-medicaid-state-plan-spa-oh-10-006-attachment.pdf", 48): 90,
    ("us-ga-cms-chip-state-plan-spa-ga-13-0016-mc1-approval-package.pdf", 12): 90,
    ("us-dc-cms-medicaid-state-plan-spa-dc-14-0001-mm-approval-document.pdf", 14): 90,
    # Three ties keep the rendered read.
    ("us-ca-cms-medicaid-state-plan-spa-ca-13-004-approval-document.pdf", 31): 0,
    ("us-ky-cms-chip-state-plan-spa-ky-13-0013-approval-package.pdf", 10): 0,
    ("us-vt-cms-medicaid-state-plan-spa-vt-14-0006-mm7-approval-document.pdf", 15): 0,
    # Keep the remaining replay controls independent of the recorder too.
    ("us-ut-cms-medicaid-state-plan-spa-ut-14-0007-mm-approval-document.pdf", 21): 90,
    ("us-ut-cms-medicaid-state-plan-spa-ut-14-0007-mm-approval-document.pdf", 144): 90,
    ("us-ut-cms-medicaid-state-plan-spa-ut-14-0007-mm-approval-document.pdf", 8): 0,
    ("us-ct-cms-medicaid-state-plan-spa-ct-12-009-approval-document.pdf", 2): 0,
    ("us-ct-cms-medicaid-state-plan-spa-ct-12-009-approval-document.pdf", 4): 0,
    ("us-ky-cms-chip-state-plan-spa-ky-13-0013-approval-package.pdf", 12): 0,
    ("us-nj-cms-medicaid-state-plan-spa-nj-13-0025-mm4-approval-document.pdf", 14): 0,
    ("us-de-cms-medicaid-state-plan-spa-de-14-0006-approval-document.pdf", 11): 270,
    ("us-sd-cms-chip-state-plan-spa-sd-17-0009-approval-package.pdf", 87): 0,
    ("ca-cdss-mpp-calfresh-fsman11c.pdf", 30): 0,
}


def test_reviewed_pages_are_recorded():
    assert {(p["document"], p["page"]) for p in RECORDED} == EXPECTED_TURNS.keys()


def test_recorded_words_have_text_and_boxes():
    for page in RECORDED:
        for rows in page["reads"].values():
            assert rows
            for row in rows:
                assert isinstance(row, str)
                cells = row.split("\t", 11)
                assert cells[0] == "5" and cells[11].strip()
                left, top, width, height = map(int, cells[6:10])
                assert min(left, top) >= 0 and min(width, height) > 0


@pytest.mark.parametrize("page", RECORDED, ids=lambda p: f"{p['document']}-p{p['page']}")
def test_recorded_reads_replay_orientation_and_word_boxes(monkeypatch, page):
    osd = [
        None if answer is None else OSD_TURN_90.replace("Rotate: 90", f"Rotate: {answer}")
        for answer in page["osd"]
    ]
    reads = {
        ("page.png" if turn == "0" else f"turned-{turn}.png"): (f"turn {turn}\n", rows)
        for turn, rows in page["reads"].items()
    }
    fake = FakeTesseract(osd, reads)
    monkeypatch.setattr(documents_module.subprocess, "run", fake)
    # Use the recorded dimensions so the inverse transforms have the right origin.
    width, height = page["size"]
    pixmap = fitz.Pixmap(fitz.csGRAY, width, height, bytes(width * height), False)
    pixmap.clear_with(255)
    expected = EXPECTED_TURNS[page["document"], page["page"]]
    assert _ocr_pixmap_text(pixmap, extraction=UPRIGHT) == f"turn {expected}\n"


@pytest.mark.parametrize("value", ["yes", 1, None, "true"])
def test_ocr_orientation_must_be_a_boolean(value):
    with pytest.raises(ValueError, match="ocr_orientation must be true or false"):
        documents_module._pdf_ocr_orientation({"ocr_orientation": value})


confidences = st.lists(st.floats(min_value=0, max_value=100, allow_nan=False), max_size=60)


def _read_words(confidences) -> int:
    return sum(c >= documents_module._OCR_CONFIDENT_WORD for c in confidences)


def _same_box_gate(turned, rendered):
    def read(values):
        return _TesseractRead("", tuple(
            documents_module._TesseractWord("word", c, (1, 1, 1, 1), (0, 0, 1, 1)) for c in values
        ))

    return _turned_read_is_better(read(turned), read(rendered), degrees=90, width=1, height=1)


@settings(max_examples=1000, deadline=None)
@given(confidences, confidences)
def test_the_turn_requires_both_gains(turned, rendered):
    count, original = _read_words(turned), _read_words(rendered)
    assert _same_box_gate(turned, rendered) == (count >= 1.5 * original and count >= original + 3)
    if _same_box_gate(turned, rendered):
        assert not _same_box_gate(rendered, turned)


@settings(max_examples=500, deadline=None)
@given(confidences)
def test_the_strict_gate_is_never_a_tie(turned):
    assert not _same_box_gate(turned, turned)


@settings(max_examples=1000, deadline=None)
@given(confidences, confidences, st.floats(min_value=0, max_value=100, allow_nan=False))
def test_the_turn_gate_is_monotone_in_the_turned_read(turned, rendered, extra):
    if _same_box_gate(turned, rendered):
        assert _same_box_gate([*turned, extra], rendered)


@settings(max_examples=1000, deadline=None)
@given(confidences, confidences, st.floats(min_value=0, max_value=100, allow_nan=False))
def test_a_better_read_as_rendered_never_loses_to_a_strict_turn(turned, rendered, extra):
    if not _same_box_gate(turned, rendered):
        assert not _same_box_gate(turned, [*rendered, extra])


# ---------------------------------------------------------------------------
# Real Tesseract (CI installs it; AXIOM_CORPUS_REQUIRE_TESSERACT=1 makes a missing install
# fail these tests instead of skipping them).


def _tesseract_has(*models: str) -> bool:
    if not shutil.which("tesseract"):
        return False
    listed = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True)
    return set(models) <= set((listed.stdout + listed.stderr).split())


def real_tesseract(test):
    """Run ``test`` against the real tesseract CLI, on one thread so it does not starve the
    other test processes, with room for a slow CI runner."""
    marks = (
        pytest.mark.skipif(
            os.environ.get("AXIOM_CORPUS_REQUIRE_TESSERACT") != "1"
            and not _tesseract_has("eng", "osd"),
            reason="needs the tesseract CLI with the eng and osd models",
        ),
        pytest.mark.timeout(180),
        pytest.mark.usefixtures("one_tesseract_thread"),
    )
    for mark in marks:
        test = mark(test)
    return test


PARAGRAPH = (
    "Each applicant must report household income for the month of application. "
    "The agency counts earned income, unearned income and the value of support "
    "provided by a legally responsible relative. A pregnant woman is counted as "
    "herself plus the number of children she expects to deliver. "
)


@pytest.fixture(scope="module")
def one_tesseract_thread():
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("OMP_THREAD_LIMIT", "1")
        yield


@pytest.fixture(scope="module")
def upright_page(one_tesseract_thread):
    """A 6x4 inch page of typed text rendered as OCR renders it (200 dpi, no alpha), and its
    read without ``ocr_orientation``."""
    document = fitz.open()
    page = document.new_page(width=432, height=288)
    page.insert_textbox(fitz.Rect(36, 36, 396, 252), PARAGRAPH * 2, fontsize=11, fontname="tiro")
    pixmap = page.get_pixmap(dpi=200, alpha=False)
    return pixmap, _ocr_pixmap_text(pixmap, extraction={"ocr": True})


def _turn_of(pixmap) -> int:
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "page.png"
        pixmap.save(str(path))
        return _tesseract_page_turn(path)


@real_tesseract
def test_an_upright_page_reads_exactly_as_without_the_setting(upright_page):
    pixmap, without = upright_page
    assert _turn_of(pixmap) == 0
    assert _ocr_pixmap_text(pixmap, extraction=UPRIGHT) == without
    assert "legally responsible relative" in " ".join(without.split())


@real_tesseract
@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_a_turned_page_reads_as_the_upright_page(upright_page, degrees):
    pixmap, without = upright_page
    turned = _rotate_pixmap_clockwise(pixmap, degrees)
    assert _turn_of(turned) == 360 - degrees
    assert _ocr_pixmap_text(turned, extraction=UPRIGHT) == without



# Pages of the 2026-09-13 CMS state-plan scopes.
CMS_SOURCES = Path(__file__).resolve().parents[1] / "data/corpus/sources"


def _cms_page(state: str, plan: str, name: str, number: int) -> fitz.Pixmap:
    path = (
        CMS_SOURCES / f"us-{state}/policy/2026-09-13-{plan}/official-documents"
        / f"us-{state}-cms-{plan}-spa-{name}.pdf"
    )
    with fitz.open(path) as document:
        return document[number - 1].get_pixmap(dpi=200, alpha=False)


def _reads(pixmap) -> tuple[str, str]:
    on = _ocr_pixmap_text(pixmap, extraction=UPRIGHT)
    off = _ocr_pixmap_text(pixmap, extraction={"ocr": True})
    return " ".join(on.split()), " ".join(off.split())


@real_tesseract
def test_an_upright_letter_detection_calls_upside_down_reads_as_before():
    # Tesseract 5.5.3 detects this upright CMS letter as "Rotate: 180" at confidence 18.7.
    on, off = _reads(_cms_page("ct", "medicaid-state-plan", "ct-12-009-approval-document", 2))
    assert on == off
    assert "Dear Mr. Bremby" in on


@pytest.fixture
def turn_refusals(monkeypatch):
    """Report the actual veto without running OCR again or changing its decision."""
    refusals = []
    preserved = documents_module._line_is_preserved
    covered = documents_module._word_is_covered

    def check_line(line, mapped, degrees):
        if preserved(line, mapped, degrees):
            return True
        hits = [w for w in line if w.confidence >= documents_module._OCR_CONFIDENT_WORD]
        misses = []
        for word in hits:
            if covered(word, mapped):
                continue
            left, top, right, bottom = word.box
            overlaps = [
                f"{w.text!r} {w.confidence:.2f} {w.box}" for w in mapped
                if w.box[0] < right and w.box[2] > left and w.box[1] < bottom and w.box[3] > top
            ]
            reason = "digit mismatch" if covered(word._replace(text=""), mapped) else "box coverage"
            misses.append(f"{reason} for {word.text!r} {word.box}, overlaps {overlaps}")
        veto = "majority confident" if 2 * len(hits) > len(line) else "no local gain"
        words = " ".join(f"{w.text!r} {w.confidence:.2f} {w.box}" for w in line)
        refusals.append(
            f"{degrees}° line {line[0].line}: {veto} ({len(hits)}/{len(line)}): {words}. "
            f"Misses: {misses}"
        )
        return False

    monkeypatch.setattr(documents_module, "_line_is_preserved", check_line)
    return refusals


@real_tesseract
def test_a_sideways_chart_recovers_the_director(turn_refusals):
    pixmap = _cms_page("ut", "medicaid-state-plan", "ut-14-0004-mm-approval-document", 24)
    on, off = _reads(pixmap)
    upright = _ocr_pixmap_text(_rotate_pixmap_clockwise(pixmap, 90), extraction={"ocr": True})
    assert "Executive Director" in upright and "David Patton" in upright
    assert "Executive Director" not in off
    assert on == " ".join(upright.split()), turn_refusals or "No line veto. Check OSD and page gains."


@pytest.mark.parametrize("turned_shift", [-5, 0, 5])
def test_recorded_chart_tolerates_confidence_changes(turn_refusals, turned_shift):
    page = next(p for p in RECORDED if "ut-14-0004-mm" in p["document"] and p["page"] == 24)
    width, height = page["size"]
    reads = []
    # This promotes both an isolated stroke and a second upside-down word
    # above 70. Neither gives the chart a line of horizontal text.
    for angle, shift in [("0", 5), ("90", turned_shift)]:
        words = documents_module._tsv_words("\n".join([TSV_HEADER, *page["reads"][angle]]))
        reads.append(_TesseractRead("", tuple(
            w._replace(confidence=max(0, min(100, w.confidence + shift))) for w in words
        )))
    rendered, turned = reads
    assert _turned_read_is_better(
        turned, rendered, degrees=90, width=width, height=height
    ), turn_refusals


def test_utah_chart_tesseract_550_line(turn_refusals):
    # CI run 50038383665 logged this rendered line and no coverage for
    # ":0". It didn't log candidate boxes. Give the turn its page gain
    # away from the line so neither confident fragment has coverage.
    word = documents_module._TesseractWord
    line = (1, 13, 1, 2)
    rendered = (
        word("UowezuouIny", 1.56, line, (948, 122, 960, 233)),
        word(":0", 70.63, line, (941, 218, 969, 233)),
        word("neaing", 82.24, line, (947, 239, 959, 288)),
    )
    turned = tuple(word("other", 95, line, (i, 0, i + 8, 10)) for i in range(0, 50, 10))
    assert _turned_read_is_better(
        _TesseractRead("", turned), _TesseractRead("", rendered),
        degrees=90, width=1707, height=2200,
    ), turn_refusals


@real_tesseract
def test_a_sideways_slide_recovers_spouse_of_applicant():
    on, off = _reads(_cms_page("ut", "medicaid-state-plan", "ut-14-0007-mm-approval-document", 21))
    assert "Spouse of Applicant" not in off
    assert "Spouse of Applicant" in on


def _extract_text(pdf: bytes, **options) -> str:
    (block,) = documents_module._extract_pdf_blocks(pdf, extraction={"force_ocr": True, **options})
    return " ".join(block.body.split())


@real_tesseract
def test_upright_numbers_survive_a_confidence_tie():
    row = "609 696 669 900 999 906"
    with fitz.open() as document:
        page = document.new_page(width=310, height=185)
        for i in range(7):
            page.insert_text((15, 25 + 23 * i), row, fontsize=16, fontname="helv")
        pdf = document.tobytes()
    expected = " ".join([row] * 7)
    assert _extract_text(pdf) == expected
    assert _extract_text(pdf, ocr_orientation=True) == expected


@real_tesseract
def test_a_turn_preserves_standalone_66():
    with fitz.open() as document:
        page = document.new_page(width=432, height=288)
        page.insert_textbox(
            fitz.Rect(36, 55, 396, 270), PARAGRAPH * 2, fontsize=11, fontname="tiro", rotate=180
        )
        page.insert_text((95, 33), "66", fontsize=22, fontname="helv")
        pdf = document.tobytes()
    off = _extract_text(pdf)
    assert "66" in off.split()
    assert _extract_text(pdf, ocr_orientation=True) == off


@given(st.text(alphabet="ABC$.,0123456789", max_size=8), st.integers(0, 9), st.integers(70, 100))
def test_coverage_requires_exact_text_for_digits(prefix, digit, confidence):
    text = f"{prefix}{digit}"
    word = documents_module._TesseractWord(text, confidence, (1, 1, 1, 1), (0, 0, 30, 10))
    covered = documents_module._word_is_covered
    assert covered(word, [word])
    assert not covered(word, [word._replace(text=f"{prefix}{(digit + 1) % 10}")])
    assert not covered(word, [word._replace(text=f"A{text}")])


ELIGIBILITY = (
    "Annual income limit is $24,650. Effective July 2026.",
    "Do not count the income of children.",
)


def _mixed_pdf(
    position: str, *, rotation: int = 0, lines=ELIGIBILITY, margin=15, offset=0, table_x=40, table_y=398
) -> bytes:
    with fitz.open() as document:
        page = document.new_page(width=446, height=422)
        y = {"above": 26, "below": 370, "beside": 180, "between": 203}[position]
        for i, line in enumerate(lines):
            page.insert_text(
                (margin, y + offset + i * 22), line, fontsize=10 if position == "beside" else 14
            )
        for i in range(10):
            x, bottom, size = table_x + i * 38, table_y, 14
            if position == "below":
                bottom = 320
            elif position == "beside":
                x = 280 + i * 17
            elif position == "between":
                x, bottom, size = 55 + (i % 5) * 76, 180 if i < 5 else 410, 9
            page.insert_text(
                (x, bottom), f"Household {i + 1} monthly benefit is $609", fontsize=size, rotate=90
            )
        page.set_rotation(rotation)
        return document.tobytes()


@real_tesseract
@pytest.mark.parametrize("position", ["above", "below", "beside", "between"])
def test_mixed_page_keeps_both_eligibility_lines(position):
    pdf = _mixed_pdf(position)
    off = _extract_text(pdf)
    on = _extract_text(pdf, ocr_orientation=True)
    for line in ELIGIBILITY:
        assert line in off
        assert line in on


@real_tesseract
def test_mixed_page_rotated_180_keeps_the_table():
    pdf = _mixed_pdf("above", rotation=180)
    off = _extract_text(pdf)
    assert "monthly benefit" in off
    assert _extract_text(pdf, ocr_orientation=True) == off


@settings(max_examples=200)
@given(
    st.sampled_from([90, 180, 270]),
    st.integers(1, 300), st.integers(1, 300),
    st.integers(1, 80), st.integers(1, 80),
)
def test_confident_word_boxes_map_back_to_rendered_pixels(turn, x, y, w, h):
    width, height = 420, 510
    box = (x, y, x + w, y + h)
    rotated = {
        90: (height - y - h, x, height - y, x + w),
        180: (width - x - w, height - y - h, width - x, height - y),
        270: (y, width - x - w, y + h, width - x),
    }
    assert documents_module._rendered_box(rotated[turn], turn, width, height) == box


@pytest.mark.parametrize(
    "original, candidate, accepted",
    [
        (["EL"], None, True),
        (["EL", "jo"], None, False),
        (["EL", "jo"], "jo", False),
        (["Income"], None, False),
        (["609"], None, False),
        (["609"], "906", False),
        (["$6.90"], "$9.60", False),
        (["609"], "609", True),
        (["Income"], "income", True),
    ],
)
def test_only_one_isolated_short_fragment_may_go_uncovered(original, candidate, accepted):
    word = documents_module._TesseractWord
    line = (1, 1, 1, 1)
    rendered = tuple(word(t, 70, line, (10 + i * 20, 10, 20 + i * 20, 20))
                     for i, t in enumerate(original))
    # A 180° turn on a 100x60 page. No number of confident words elsewhere
    # compensates for missing words here, even with a 69-confidence match.
    turned = [word("other", 95, line, (0, 0, 10, 10))] * 10
    turned.append(word(original[0], 69, line, (80, 40, 90, 50)))
    if candidate:
        x = 80 - (len(original) - 1) * 20
        turned.append(word(candidate, 70, line, (x, 40, x + 10, 50)))
    assert _turned_read_is_better(
        _TesseractRead("", tuple(turned)), _TesseractRead("", rendered),
        degrees=180, width=100, height=60,
    ) is accepted


@given(st.integers(70, 100), st.integers(0, 69))
def test_a_turned_page_can_have_isolated_confident_junk(high, low):
    word = documents_module._TesseractWord
    # Two sideways lines. Each has one confident fragment in an otherwise
    # unreadable name. The upright read gets the titles but misses the names.
    rendered = []
    turned = []
    for i, fragment in enumerate(("ueoung", "wir")):
        line = (1, 1, 1, i + 1)
        x = 10 + 30 * i
        rendered.extend([
            word(fragment, high, line, (x, 10, x + 10, 50)),
            word("Her", low, line, (x, 55, x + 10, 80)),
        ])
        for j, text in enumerate(("Office", "of", "Health")):
            turned.append(word(text, 95, line, (j * 30, x, j * 30 + 25, x + 10)))
    assert _turned_read_is_better(
        _TesseractRead("", tuple(turned)), _TesseractRead("", tuple(rendered)),
        degrees=90, width=60, height=180,
    )


@pytest.mark.parametrize("degrees", [90, 180, 270])
@pytest.mark.parametrize(
    "labels", [("CA", "UT"), ("NO", "OR"), ("6", "9"), ("609", "696"), ("Income", "Limit")]
)
def test_stacked_horizontal_labels_block_a_turn(degrees, labels):
    word = documents_module._TesseractWord
    line = (1, 1, 1, 1)
    rendered = (
        word(labels[0], 96, line, (10, 10, 40, 20)),
        word(labels[1], 96, line, (10, 40, 40, 50)),
    )
    turned = tuple(word("other", 95, line, (i, 0, i + 8, 10)) for i in range(0, 50, 10))
    assert not _turned_read_is_better(
        _TesseractRead("", turned), _TesseractRead("", rendered),
        degrees=degrees, width=100, height=100,
    )


@given(st.sampled_from([90, 270]), st.integers(70, 100), st.integers(70, 100))
def test_only_sideways_fragments_can_be_lost_together(degrees, first, second):
    word = documents_module._TesseractWord
    line = (1, 1, 1, 1)
    a = word("Jog", first, line, (10, 10, 22, 31))
    b = word("Wawesnqwisy", second, line, (10, 51, 22, 148))
    preserved = documents_module._line_is_preserved
    assert preserved([a, b], [], degrees)
    assert not preserved([a, b], [], 180)
    assert not preserved([a, b._replace(text="609")], [], degrees)
    assert not preserved([a], [], degrees)
    # The same two narrow boxes side by side can be upright text.
    assert not preserved([a, b._replace(box=(35, 10, 47, 107))], [], degrees)
    # A column alone is insufficient, even when half the boxes are tall.
    ca = word("CA", first, line, (10, 10, 40, 20))
    ut = word("UT", second, line, (10, 40, 40, 50))
    assert not preserved([ca, ut], [], degrees)
    assert not preserved([ca, b], [], degrees)
    # Count low-confidence words too, in both directions.
    assert preserved([ca, b, a._replace(box=(10, 150, 22, 175), confidence=0)], [], degrees)
    assert not preserved([a, b, ca._replace(confidence=0), ut._replace(confidence=0)], [], degrees)


@given(st.integers(70, 100), st.integers(0, 69))
def test_numbers_need_local_support_to_change(high, low):
    word = documents_module._TesseractWord
    line = (1, 1, 1, 1)
    number = word("696", high, line, (10, 10, 40, 20))
    label = word("oN", low, line, (50, 10, 70, 20))
    # On a 180° turn the number is ambiguous. The table elsewhere on
    # the page clears both page gains, even with no gain on this line.
    table = [word("row", 95, (1, 2, 1, i), (0, i * 10, 20, i * 10 + 8)) for i in range(1, 6)]
    turned = [*table, word("969", high, line, (60, 80, 90, 90))]

    def accepts(*original):
        return _turned_read_is_better(
            _TesseractRead("", tuple(turned)), _TesseractRead("", original),
            degrees=180, width=100, height=100,
        )

    assert not accepts(number)
    assert not accepts(number, label)
    turned.append(word("No", high, line, (30, 80, 50, 90)))
    assert not accepts(number)
    assert not accepts(number, label._replace(confidence=high))
    assert accepts(number, label)


def test_overlapping_slivers_do_not_cover_a_word():
    word = documents_module._TesseractWord("text", 95, (1, 1, 1, 1), (0, 0, 20, 20))
    covered = documents_module._word_is_covered
    assert not covered(word, [word._replace(box=(12, 0, 32, 20))] * 10)
    assert not covered(word, [word._replace(box=(0, 0, 7, 20))])
    assert covered(word, [word._replace(box=(0, 0, 8, 20))])
    assert covered(word, [word._replace(box=(10, 0, 30, 20))])


@real_tesseract
@settings(max_examples=6, deadline=None, derandomize=True)
@example(15, 0, 40, 398)
@given(st.integers(10, 55), st.integers(0, 25), st.integers(20, 60), st.integers(365, 415))
def test_mixed_page_preserves_correct_words_and_numbers(margin, offset, table_x, table_y):
    lines = ("Annual income limit is $68,900. Effective July 2026.", ELIGIBILITY[1])
    pdf = _mixed_pdf(
        "above", lines=lines, margin=margin, offset=offset, table_x=table_x, table_y=table_y
    )
    rows = [f"Household {i} monthly benefit is $609" for i in range(1, 11)]

    def tokens(text):
        return Counter(re.findall(r"[A-Za-z]+|\d+(?:[,.]\d+)*", text))

    known = tokens(" ".join([*lines, *rows]))
    correct = known & tokens(_extract_text(pdf))
    assert correct["income"] and correct["68,900"]
    assert correct <= tokens(_extract_text(pdf, ocr_orientation=True))
