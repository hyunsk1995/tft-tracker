"""출력물(Discord 메시지, 웹페이지, CSV) 테스트."""

import csv
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import discord_notify
import history
import report
from tests.helpers import in_temp_dir, make_row


def sample_rows() -> list[dict]:
    return [
        make_row("가", "A팀", "E1 69", 2369, "M 0", 2800, 84, [5, 3, 7, 1, 1, 3]),
        make_row("나", "A팀", "P4 5", 1605, "P4 0", 1600, 20, [1]),
        make_row("다", "B팀", "조회실패", None, "E4 0", 2000, None, [], error="네트워크 오류"),
        make_row("라", "B팀", "UR 0", 0, "E4 0", 2000, None, []),
    ]


def write_csv(rows: list[dict], path: str) -> None:
    """main.py와 같은 방식으로 CSV를 쓴다."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class DiscordMessageTest(unittest.TestCase):
    def test_csv_round_trip_and_message(self):
        rows = sample_rows()
        with in_temp_dir():
            write_csv(rows, discord_notify.LATEST_CSV)
            loaded = discord_notify.load_rows()
        for got, want in zip(loaded, rows):
            self.assertEqual(got["남은LP"], want["남은LP"])
            self.assertEqual(got["변화LP"], want["변화LP"])
            self.assertEqual(got["최근10판"], want["최근10판"])

        msg = discord_notify.build_message(loaded)
        self.assertIn("**A팀** · 남은 합 431 LP (어제 대비 +104)", msg)
        self.assertIn("• 가 — Emerald 1 69 LP · 남은 431 LP (+84) · 최근 5 3 7 1 1", msg)
        self.assertIn("• 나 — 달성 완료", msg)
        self.assertIn("• 다 — 조회 실패 (네트워크 오류)", msg)
        self.assertIn("• 라 — Unranked · 남은 2,000 LP (+0) · 최근 -", msg)
        self.assertIn("🎉 달성자: 나", msg)
        self.assertLess(len(msg), 2000)   # Discord 메시지 길이 제한

    def test_send_without_webhook_returns_false(self):
        with mock.patch.dict("os.environ", {"DISCORD_WEBHOOK_URL": ""}):
            self.assertFalse(discord_notify.send_to_discord("hi"))


class ReportTest(unittest.TestCase):
    def history(self, rows: list[dict]) -> list[dict]:
        now = datetime(2026, 12, 14, 22, 0)
        out = []
        for h in range(30, -1, -1):
            players = [dict(r, 누적점수=None if r["누적점수"] is None else r["누적점수"] - h * 5)
                       for r in rows]
            out.append({"timestamp": (now - timedelta(hours=h)).isoformat(timespec="seconds"),
                        "players": players})
        return out

    def test_eta_uses_recent_rate(self):
        rows = sample_rows()
        etas = report._compute_etas(self.history(rows), rows)
        self.assertIn("시속 5.0 LP", etas["가"])    # 시간당 5점씩 오르는 데이터
        self.assertNotIn("나", etas)                # 이미 달성
        self.assertNotIn("다", etas)                # 조회 실패
        self.assertEqual(report._compute_etas([], rows), {})

    def test_trend_svg_has_a_line_per_player(self):
        rows = sample_rows()
        svg = report._trend_svg(self.history(rows))
        self.assertEqual(svg.count("<polyline"), 3)   # 조회 실패한 '다' 제외
        self.assertEqual(report._trend_svg([]), "")

    def test_build_html_writes_page(self):
        rows = sample_rows()
        with in_temp_dir(), mock.patch.object(history, "HISTORY_FILE", Path("h.json")):
            history.save_history(self.history(rows), rows)
            report.build_html(rows, {"나": "2026-12-10 21:00"})
            page = (report.PAGES_DIR / "index.html").read_text(encoding="utf-8")
        for name in "가나다라":
            self.assertIn(name, page)
        self.assertIn("Emerald 1 69 LP", page)
        self.assertIn("Master", page)
        self.assertIn("<svg", page)
        self.assertTrue(page.rstrip().endswith("</html>"))

    def test_html_is_escaped(self):
        rows = sample_rows()
        rows[0]["이름"] = "<script>x</script>"
        with in_temp_dir(), mock.patch.object(history, "HISTORY_FILE", Path("h.json")):
            report.build_html(rows, {})
            page = (report.PAGES_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>x</script>", page)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", page)


if __name__ == "__main__":
    unittest.main()
