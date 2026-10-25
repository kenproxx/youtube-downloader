import json
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
import random
import shutil
import subprocess
import psutil
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

import yt_dlp
from yt_dlp.downloader.external import Aria2cFD
from yt_dlp.utils import DownloadError



def aria2_connection_limit(requested: int, info_dict: dict) -> int:
    """Avoid redundant connections; never use an estimated size as an exact one."""
    size = info_dict.get("filesize")
    if type(size) is not int or size <= 0:
        return requested
    mib = 1024 * 1024
    if size < 2 * mib:
        return 1
    return min(requested, size // mib)


def tune_aria2_command(cmd: list[str], info_dict: dict) -> tuple[list[str], int, int]:
    """Cap direct HTTP connections without touching yt-dlp's transport options.

    Parse only option positions before '--'; option values (especially headers)
    and URLs must never be mistaken for switches. Last duplicate wins in aria2.
    """
    original = list(cmd)
    if "--" not in cmd:
        return original, 1, 1
    end = cmd.index("--")
    limits = {}
    spans = []
    value_options = {"--header", "--out", "--dir", "--load-cookies",
                     "--save-cookies", "--all-proxy", "--interface",
                     "--referer", "--user-agent", "-o", "-d", "-k", "-j"}
    index = 1
    while index < end:
        token = cmd[index]
        match = re.fullmatch(r"(-x|-s)(.*)|(--max-connection-per-server|--split)(?:=(.*))?", token)
        if match:
            flag = match.group(1) or match.group(3)
            value = match.group(2) if match.group(1) else match.group(4)
            stop = index + 1
            if not value:
                if stop >= end:
                    return original, 1, 1
                value = cmd[stop]
                stop += 1
            try:
                limit = int(value)
            except ValueError:
                return original, 1, 1
            if not 1 <= limit <= 16:
                return original, 1, 1
            limits["x" if flag in ("-x", "--max-connection-per-server") else "s"] = limit
            spans.append((index, stop))
            index = stop
            continue
        index += 1
        if "=" not in token and index < end and (
            token in value_options
            or (token.startswith("--") and not cmd[index].startswith("-"))
        ):
            index += 1
    if set(limits) != {"x", "s"}:
        return original, 1, 1
    requested = min(limits.values())
    protocol = info_dict.get("protocol")
    if (urlparse(info_dict.get("url") or "").scheme.lower() not in {"http", "https"}
            or protocol not in (None, "http", "https")):
        return original, requested, requested
    effective = aria2_connection_limit(requested, info_dict)
    if effective == requested:
        return original, requested, effective
    removed = {i for start, stop in spans for i in range(start, stop)}
    options = [token for i, token in enumerate(cmd[:end]) if i not in removed]
    return options + ["-x", str(effective), "-s", str(effective)] + cmd[end:], requested, effective



APP_NAME = "YouTubeDownloader"
APP_VERSION = "4.14.1 Portable"

_ACTIVE_DOWNLOADER_APP = None
_ORIGINAL_ARIA2_CALL_PROCESS = Aria2cFD._call_process


def _patched_aria2_call_process(fd_self, cmd, info_dict):
    app = _ACTIVE_DOWNLOADER_APP
    if app is None:
        return _ORIGINAL_ARIA2_CALL_PROCESS(fd_self, cmd, info_dict)
    return app._run_aria2_process_with_progress(cmd, info_dict)


# Patch only this process-launch point; yt-dlp still builds the aria2 command,
# cookies, headers and output paths itself.
Aria2cFD._call_process = _patched_aria2_call_process

CONFIG_DIR = Path(os.getenv("APPDATA", Path.home())) / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_SETTINGS = {
    "quality": "1080",
    "container": "MP4",
    "download_folder": str(Path.home() / "Downloads"),
    "language": "vi",
    "auth_browser": "none",
    "cookie_file": "",
    "connections": "8",
}

QUALITY_VALUES = ["360", "480", "720", "1080", "1440", "2160", "Best"]

CONTAINER_VALUES = ["MP4", "MKV", "WEBM"]
CONNECTION_VALUES = ["1", "2", "4", "8", "16"]

TRANSLATIONS = {
    "vi": {
        "aria2_connections_adjusted": "Điều chỉnh kết nối theo kích thước file: {requested} → {effective}.",
        "window_title": "YouTube Downloader",
        "config": "Cấu hình",
        "quality": "Chất lượng:",
        "file_ext": "Đuôi file:",
        "download_folder": "Thư mục tải:",
        "choose_folder": "Chọn thư mục",
        "checking_runtime": "Đang kiểm tra runtime tích hợp...",
        "runtime_missing": "Thiếu runtime: {items}",
        "not_ready": "Chưa sẵn sàng",
        "missing_runtime_title": "Thiếu runtime",
        "missing_runtime_msg": (
            "Không tìm thấy:\\n\\n{items}\\n\\n"
            "Nếu đang chạy source, hãy chạy prepare_runtime.ps1.\\n"
            "Nếu đang chạy EXE, hãy build lại bằng build.bat."
        ),
        "runtime_ready": "Portable: FFmpeg ✓   FFprobe ✓   Deno ✓   Python tích hợp ✓",
        "ready": "Sẵn sàng",
        "single_tab": "Tải 1 video",
        "multi_tab": "Tải nhiều video",
        "youtube_link": "Link YouTube:",
        "download_video": "Tải video",
        "multi_hint": (
            "Nhập nhiều link. Có thể cách nhau bằng dấu cách, "
            "dấu phẩy hoặc xuống dòng:"
        ),
        "download_all": "Tải tất cả",
        "progress": "Tiến trình",
        "starting": "Khởi động...",
        "log": "Nhật ký",
        "missing_link_title": "Thiếu link",
        "missing_link_single": "Hãy nhập link YouTube.",
        "missing_link_multi": "Hãy nhập ít nhất một link YouTube.",
        "downloading_title": "Đang tải",
        "already_downloading": "App đang có một lượt tải khác.",
        "missing_folder_title": "Thiếu thư mục",
        "missing_folder": "Hãy chọn thư mục tải.",
        "folder_error": "Lỗi thư mục",
        "remaining": "còn ~{eta}s",
        "remaining_exact": "còn {eta}",
        "remaining_approx": "còn ~{eta}",
        "speed_calculating": "đang tính tốc độ...",
        "eta_calculating": "ETA: --",
        "processing": "100% - đang ghép/xử lý file...",
        "downloading_n": "Đang tải {index}/{total} ({quality}, {container})",
        "done": "Hoàn tất.",
        "download_failed": "Tải thất bại: {error}",
        "batch_done": "Hoàn tất: {success} thành công, {failed} thất bại",
        "complete_title": "Hoàn tất",
        "complete_success": "Đã tải xong {count} video.",
        "complete_partial": (
            "Thành công: {success}\\n"
            "Thất bại: {failed}\\n\\n"
            "Xem phần Nhật ký để biết chi tiết."
        ),
        "403_retry": (
            "Phát hiện HTTP 403 từ luồng tải trực tiếp. "
            "Đang tự động thử lại bằng HLS/web_safari..."
        ),
        "403_status": "HTTP 403 - đang thử phương án HLS dự phòng",
        "retrying": "Đang thử lại...",
        "fallback_success": "Phương án HLS dự phòng thành công.",
        "hls_default_retry": (
            "web_safari vẫn không có format video. "
            "Đang thử HLS bằng client mặc định..."
        ),
        "hls_unavailable_no_auth": (
            "YouTube hiện không cung cấp format HLS có thể tải cho video này. "
            "Nếu lỗi lặp lại, hãy chọn Xác thực bằng Chrome/Edge/Firefox/Brave "
            "đang đăng nhập YouTube rồi thử lại."
        ),
        "hls_unavailable_auth": (
            "YouTube hiện không cung cấp format HLS có thể tải cho video này "
            "dù đã dùng xác thực. Hãy thử lại sau hoặc đổi trình duyệt xác thực."
        ),
        "config_save_error": "Không thể lưu cấu hình: {error}",
        "lang_button": "EN",
        "best": "Tốt nhất",
        "pause": "Tạm dừng",
        "resume": "Tiếp tục",
        "paused": "Đã tạm dừng",
        "pause_log": "Đã tạm dừng tải.",
        "resume_log": "Tiếp tục tải.",
        "waiting_paused": "Đang tạm dừng...",
        "authentication": "Xác thực:",
        "auth_none": "Không dùng",
        "auth_chrome": "Chrome",
        "auth_edge": "Edge",
        "auth_firefox": "Firefox",
        "auth_brave": "Brave",
        "anti_bot_title": "YouTube yêu cầu xác thực",
        "anti_bot_no_auth": (
            "YouTube yêu cầu xác nhận bạn không phải bot.\n\n"
            "Lượt tải nhiều video đã được dừng để tránh gửi thêm request lỗi.\n\n"
            "Hãy đăng nhập YouTube trên Chrome, Edge, Firefox hoặc Brave, "
            "sau đó chọn trình duyệt đó ở mục Xác thực và tải lại."
        ),
        "anti_bot_with_auth": (
            "YouTube vẫn yêu cầu xác thực dù đang dùng cookie từ {browser}.\n\n"
            "Lượt tải nhiều video đã được dừng để tránh gửi thêm request lỗi.\n\n"
            "Hãy kiểm tra bạn vẫn đang đăng nhập YouTube trong trình duyệt đã chọn. "
            "Nếu việc đọc cookie bị lỗi, hãy thử đóng hoàn toàn trình duyệt rồi chạy lại."
        ),
        "anti_bot_log": "Phát hiện anti-bot của YouTube. Dừng batch ngay lập tức.",
        "batch_stopped_antibot": (
            "Đã dừng batch do YouTube yêu cầu xác thực: "
            "{success} thành công, {failed} thất bại."
        ),
        "waiting_between": "Chờ {seconds}s trước video tiếp theo...",
        "cookie_browser_log": "Xác thực bằng cookie từ trình duyệt: {browser}",
        "auth_cookie_file": "Cookies.txt",
        "cookie_file": "Tệp cookie:",
        "choose_cookie_file": "Chọn file",
        "cookie_file_missing_title": "Thiếu tệp cookie",
        "cookie_file_missing": "Hãy chọn file cookies.txt hợp lệ.",
        "cookie_file_invalid_title": "Tệp cookie không hợp lệ",
        "cookie_file_invalid": (
            "File cookie phải ở định dạng Netscape/Mozilla và bắt đầu bằng "
            "'# Netscape HTTP Cookie File' hoặc '# HTTP Cookie File'."
        ),
        "browser_cookie_missing_title": "Không tìm thấy cookie trình duyệt",
        "browser_cookie_missing": (
            "Không tìm thấy cơ sở dữ liệu cookie của {browser}.\n\n"
            "Có thể bạn đang dùng profile/channel khác, Chrome Portable, hoặc trình duyệt này "
            "chưa có phiên đăng nhập.\n\n"
            "Bạn có thể chọn trình duyệt khác hoặc chọn Cookies.txt ở mục Xác thực."
        ),
        "browser_cookie_profile": "Dùng profile cookie: {profile}",
        "cookie_access_title": "Không thể đọc cookie",
        "cookie_access_error": (
            "Không thể đọc cookie từ {browser}. Batch đã dừng để tránh lặp lỗi.\n\n"
            "Nếu trình duyệt đang mở, hãy đóng hoàn toàn rồi thử lại. "
            "Nếu vẫn lỗi, hãy dùng Firefox hoặc xuất Cookies.txt.\n\nChi tiết: {error}"
        ),
        "pause_editable": "Đã tạm dừng. Có thể sửa cấu hình; thay đổi áp dụng từ video tiếp theo.",
        "resume_settings": "Tiếp tục tải. Cấu hình mới sẽ áp dụng từ video tiếp theo.",
        "connections": "Luồng song song:",
        "connections_hint": "1 = tắt tăng tốc",
        "parallel_log": "Tải song song: {connections} luồng",
        "parallel_native": "Tải song song: tắt (native)",
        "aria2_fallback": (
            "aria2c bị máy chủ từ chối (mã {code}). "
            "Đang tự động thử lại bằng downloader native của yt-dlp..."
        ),
        "aria2_disabled_job": (
            "Đã tắt aria2c cho phần còn lại của lượt tải này để tránh lặp lại lỗi. "
            "DASH/HLS vẫn tiếp tục dùng nhiều fragment song song."
        ),
        "aria2_native_success": "Tải lại bằng downloader native thành công.",
        "aria2_native_failed": "Downloader native cũng thất bại: {error}",
        "aria2_status": "aria2c lỗi - đang chuyển sang downloader native",
        "aria2_connecting": "Đang khởi tạo tải {connections} luồng...",
        "aria2_waiting": "Đang kết nối máy chủ YouTube...",
        "aria2_start_timeout": (
            "aria2c chưa nhận được dữ liệu trong {seconds}s. "
            "Đang chuyển sang downloader native..."
        ),
        "aria2_start_timeout_log": (
            "aria2c không có dữ liệu trong {seconds}s đầu tiên; "
            "tự động fallback sang yt-dlp native."
        ),
        "hide_cookie_log": "Ẩn log cookie tạm",
        "runtime_ready": "Portable: FFmpeg ✓   FFprobe ✓   Deno ✓   aria2c ✓   Python tích hợp ✓",
        "skip_duplicate": "Bỏ qua video trùng lặp/đã tồn tại: {title}",
        "skipped": "Bỏ qua: {count}",
        "batch_done": "Hoàn tất: {success} thành công, {failed} thất bại, {skipped} bỏ qua",
        "complete_partial": (
            "Thành công: {success}\n"
            "Thất bại: {failed}\n"
            "Bỏ qua: {skipped}\n\n"
            "Xem phần Nhật ký để biết chi tiết."
        ),
        "queue_tab": "Danh sách tải",
        "queue_no": "#",
        "queue_title": "Tên video",
        "queue_status": "Trạng thái",
        "queue_reason": "Lý do / Chi tiết",
        "queue_pending": "Chờ tải",
        "queue_extracting": "Đang lấy thông tin",
        "queue_downloading": "Đang tải",
        "queue_processing": "Đang xử lý",
        "queue_done": "Hoàn tất",
        "queue_skip_duplicate": "Skip - Duplicate",
        "queue_skip_existing": "Skip - Đã tồn tại",
        "queue_error": "Lỗi",
        "queue_not_run": "Chưa tải",
        "queue_paused": "Tạm dừng",
        "queue_unknown_title": "Đang lấy tên video...",
        "duplicate_reason": "Trùng với mục #{index}",
        "existing_reason": "File đầu ra đã tồn tại / yt-dlp đã tải trước đó",
        "stopped_antibot_reason": "Batch đã dừng do YouTube yêu cầu xác thực",
        "stopped_cookie_reason": "Batch đã dừng do lỗi đọc cookie",
        "current_video": "Video hiện tại: {title}",
        "current_video_preparing": "Video hiện tại: đang lấy tên...",
        "current_video_none": "Video hiện tại: —",
        "downloading_named": (
            "Đang tải {index}/{total}: {title} "
            "({quality}, {container})"
        ),
        "queue_summary": (
            "Tổng: {total} | Hoàn tất: {done} | Đang tải: {active} | "
            "Skip: {skipped} | Lỗi: {failed}"
        ),
        "queue_remove": "✕ Loại bỏ",
        "queue_remove_current_title": "Không thể loại bỏ",
        "queue_remove_current": (
            "Video đang tải hiện tại không thể loại bỏ trực tiếp. "
            "Bạn có thể loại bỏ các video đang chờ mà không cần tạm dừng."
        ),
        "queue_prefetch": "Đang lấy tên video {index}/{total}...",
        "queue_prefetch_done": "Đã lấy tên video. Bắt đầu tải...",
        "queue_prefetch_failed": "Chưa lấy được tên trước; sẽ thử lại khi tải",
        "queue_prefetch_log_error": "Không lấy được tên qua oEmbed: {url} | {error}",
        "queue_prefetch_source": "Đang lấy tên video qua YouTube oEmbed...",
        "queue_removed_log": "Đã loại bỏ {count} video khỏi danh sách tải.",
        "queue_check_existing": "Đang kiểm tra file đã tồn tại {index}/{total}...",
        "queue_check_existing_done": (
            "Đã kiểm tra file hiện có. Bắt đầu tải {count} video còn lại..."
        ),
        "queue_existing_filename": "Đã tồn tại trong thư mục tải: {filename}",
        "page_reload_retry": (
            "YouTube trả về 'The page needs to be reloaded'. "
            "Đợi 2 giây và thử lại đúng 1 lần bằng phiên extractor mới..."
        ),
        "page_reload_status": "YouTube yêu cầu tải lại trang - đang thử lại 1 lần...",
        "page_reload_recovered": "Thử lại sau lỗi reload thành công.",
        "page_reload_title": "YouTube player cần tải lại",
        "page_reload_failed": (
            "YouTube vẫn trả về 'The page needs to be reloaded' sau lần thử lại. "
            "Batch đã được dừng để tránh lặp lỗi trên các video còn lại.\n\n"
            "Bản build mới sẽ cập nhật yt-dlp + EJS đồng bộ. Nếu vẫn lặp lại, "
            "hãy thử Xác thực bằng trình duyệt đang đăng nhập YouTube."
        ),
        "page_reload_log": (
            "Lỗi 'The page needs to be reloaded' vẫn còn sau 1 lần retry. "
            "Dừng batch để tránh spam request."
        ),
        "stopped_reload_reason": (
            "Batch đã dừng do YouTube player trả về 'The page needs to be reloaded'"
        ),
    },
    "en": {
        "aria2_connections_adjusted": "Connections adjusted for file size: {requested} → {effective}.",
        "window_title": "YouTube Downloader",
        "config": "Settings",
        "quality": "Quality:",
        "file_ext": "File type:",
        "download_folder": "Download folder:",
        "choose_folder": "Choose folder",
        "checking_runtime": "Checking bundled runtime...",
        "runtime_missing": "Missing runtime: {items}",
        "not_ready": "Not ready",
        "missing_runtime_title": "Missing runtime",
        "missing_runtime_msg": (
            "Could not find:\\n\\n{items}\\n\\n"
            "If you are running from source, run prepare_runtime.ps1.\\n"
            "If you are running the EXE, rebuild it with build.bat."
        ),
        "runtime_ready": "Portable: FFmpeg ✓   FFprobe ✓   Deno ✓   Embedded Python ✓",
        "ready": "Ready",
        "single_tab": "Single video",
        "multi_tab": "Multiple videos",
        "youtube_link": "YouTube URL:",
        "download_video": "Download video",
        "multi_hint": (
            "Enter multiple URLs separated by spaces, commas, "
            "or line breaks:"
        ),
        "download_all": "Download all",
        "progress": "Progress",
        "starting": "Starting...",
        "log": "Log",
        "missing_link_title": "Missing URL",
        "missing_link_single": "Enter a YouTube URL.",
        "missing_link_multi": "Enter at least one YouTube URL.",
        "downloading_title": "Download in progress",
        "already_downloading": "Another download job is already running.",
        "missing_folder_title": "Missing folder",
        "missing_folder": "Choose a download folder.",
        "folder_error": "Folder error",
        "remaining": "~{eta}s remaining",
        "remaining_exact": "{eta} remaining",
        "remaining_approx": "~{eta} remaining",
        "speed_calculating": "calculating speed...",
        "eta_calculating": "ETA: --",
        "processing": "100% - merging/processing file...",
        "downloading_n": "Downloading {index}/{total} ({quality}, {container})",
        "done": "Completed.",
        "download_failed": "Download failed: {error}",
        "batch_done": "Completed: {success} succeeded, {failed} failed",
        "complete_title": "Completed",
        "complete_success": "Downloaded {count} video(s).",
        "complete_partial": (
            "Succeeded: {success}\\n"
            "Failed: {failed}\\n\\n"
            "See the Log section for details."
        ),
        "403_retry": (
            "HTTP 403 detected on the direct media URL. "
            "Retrying automatically with HLS/web_safari..."
        ),
        "403_status": "HTTP 403 - trying HLS fallback",
        "retrying": "Retrying...",
        "fallback_success": "HLS fallback succeeded.",
        "hls_default_retry": (
            "web_safari still has no video formats. "
            "Trying HLS with the default client..."
        ),
        "hls_unavailable_no_auth": (
            "YouTube is not currently returning a downloadable HLS format for "
            "this video. If this keeps happening, select Authentication using "
            "a Chrome/Edge/Firefox/Brave profile signed in to YouTube and retry."
        ),
        "hls_unavailable_auth": (
            "YouTube is not currently returning a downloadable HLS format for "
            "this video even with authentication. Try again later or use a "
            "different authenticated browser."
        ),
        "config_save_error": "Could not save settings: {error}",
        "lang_button": "VI",
        "best": "Best",
        "pause": "Pause",
        "resume": "Resume",
        "paused": "Paused",
        "pause_log": "Download paused.",
        "resume_log": "Download resumed.",
        "waiting_paused": "Paused...",
        "authentication": "Authentication:",
        "auth_none": "None",
        "auth_chrome": "Chrome",
        "auth_edge": "Edge",
        "auth_firefox": "Firefox",
        "auth_brave": "Brave",
        "anti_bot_title": "YouTube authentication required",
        "anti_bot_no_auth": (
            "YouTube is asking you to confirm that you are not a bot.\n\n"
            "The batch has been stopped to avoid sending more failing requests.\n\n"
            "Sign in to YouTube in Chrome, Edge, Firefox, or Brave, then select "
            "that browser under Authentication and try again."
        ),
        "anti_bot_with_auth": (
            "YouTube still requires authentication while using cookies from {browser}.\n\n"
            "The batch has been stopped to avoid sending more failing requests.\n\n"
            "Make sure you are still signed in to YouTube in the selected browser. "
            "If cookie access fails, try fully closing the browser and retrying."
        ),
        "anti_bot_log": "YouTube anti-bot detected. Stopping the batch immediately.",
        "batch_stopped_antibot": (
            "Batch stopped because YouTube requires authentication: "
            "{success} succeeded, {failed} failed."
        ),
        "waiting_between": "Waiting {seconds}s before the next video...",
        "cookie_browser_log": "Authentication with browser cookies: {browser}",
        "auth_cookie_file": "Cookies.txt",
        "cookie_file": "Cookie file:",
        "choose_cookie_file": "Choose file",
        "cookie_file_missing_title": "Missing cookie file",
        "cookie_file_missing": "Choose a valid cookies.txt file.",
        "cookie_file_invalid_title": "Invalid cookie file",
        "cookie_file_invalid": (
            "The cookie file must use Netscape/Mozilla format and begin with "
            "'# Netscape HTTP Cookie File' or '# HTTP Cookie File'."
        ),
        "browser_cookie_missing_title": "Browser cookies not found",
        "browser_cookie_missing": (
            "No cookie database was found for {browser}.\n\n"
            "You may be using another profile/channel, a portable browser, or this browser "
            "may not have a signed-in session.\n\n"
            "Choose another browser or select Cookies.txt under Authentication."
        ),
        "browser_cookie_profile": "Using cookie profile: {profile}",
        "cookie_access_title": "Cannot read cookies",
        "cookie_access_error": (
            "Cookies could not be read from {browser}. The batch was stopped to avoid repeated failures.\n\n"
            "If the browser is running, fully close it and try again. "
            "If the problem continues, use Firefox or export Cookies.txt.\n\nDetails: {error}"
        ),
        "pause_editable": "Paused. Settings are editable; changes apply from the next video.",
        "resume_settings": "Download resumed. New settings apply from the next video.",
        "connections": "Parallel connections:",
        "connections_hint": "1 = acceleration off",
        "parallel_log": "Parallel downloading: {connections} connections",
        "parallel_native": "Parallel downloading: off (native)",
        "aria2_fallback": (
            "aria2c was rejected by the server (code {code}). "
            "Retrying automatically with yt-dlp's native downloader..."
        ),
        "aria2_disabled_job": (
            "aria2c has been disabled for the rest of this job to avoid repeated failures. "
            "DASH/HLS can still use concurrent native fragments."
        ),
        "aria2_native_success": "Native downloader retry succeeded.",
        "aria2_native_failed": "Native downloader also failed: {error}",
        "aria2_status": "aria2c failed - switching to native downloader",
        "aria2_connecting": "Starting {connections} parallel connections...",
        "aria2_waiting": "Connecting to YouTube server...",
        "aria2_start_timeout": (
            "aria2c received no data within {seconds}s. "
            "Switching to the native downloader..."
        ),
        "aria2_start_timeout_log": (
            "aria2c received no data during the first {seconds}s; "
            "falling back to yt-dlp native automatically."
        ),
        "hide_cookie_log": "Hide temporary cookie log",
        "runtime_ready": "Portable: FFmpeg ✓   FFprobe ✓   Deno ✓   aria2c ✓   Embedded Python ✓",
        "skip_duplicate": "Skipping duplicate/already existing video: {title}",
        "skipped": "Skipped: {count}",
        "batch_done": "Completed: {success} succeeded, {failed} failed, {skipped} skipped",
        "complete_partial": (
            "Succeeded: {success}\n"
            "Failed: {failed}\n"
            "Skipped: {skipped}\n\n"
            "See the Log section for details."
        ),
        "queue_tab": "Download queue",
        "queue_no": "#",
        "queue_title": "Video title",
        "queue_status": "Status",
        "queue_reason": "Reason / Details",
        "queue_pending": "Waiting",
        "queue_extracting": "Reading metadata",
        "queue_downloading": "Downloading",
        "queue_processing": "Processing",
        "queue_done": "Completed",
        "queue_skip_duplicate": "Skip - Duplicate",
        "queue_skip_existing": "Skip - Already exists",
        "queue_error": "Error",
        "queue_not_run": "Not downloaded",
        "queue_paused": "Paused",
        "queue_unknown_title": "Reading video title...",
        "duplicate_reason": "Duplicate of item #{index}",
        "existing_reason": "Output file already exists / previously downloaded by yt-dlp",
        "stopped_antibot_reason": "Batch stopped because YouTube requires authentication",
        "stopped_cookie_reason": "Batch stopped because browser cookies could not be read",
        "current_video": "Current video: {title}",
        "current_video_preparing": "Current video: reading title...",
        "current_video_none": "Current video: —",
        "downloading_named": (
            "Downloading {index}/{total}: {title} "
            "({quality}, {container})"
        ),
        "queue_summary": (
            "Total: {total} | Completed: {done} | Active: {active} | "
            "Skipped: {skipped} | Failed: {failed}"
        ),
        "queue_remove": "✕ Remove",
        "queue_remove_current_title": "Cannot remove",
        "queue_remove_current": (
            "The video currently being downloaded cannot be removed directly. "
            "You can remove waiting videos without pausing the download."
        ),
        "queue_prefetch": "Reading video titles {index}/{total}...",
        "queue_prefetch_done": "Video titles loaded. Starting downloads...",
        "queue_prefetch_failed": "Title not available yet; it will be retried during download",
        "queue_prefetch_log_error": "Could not read title through oEmbed: {url} | {error}",
        "queue_prefetch_source": "Reading video titles through YouTube oEmbed...",
        "queue_removed_log": "Removed {count} video(s) from the download queue.",
        "queue_check_existing": "Checking existing files {index}/{total}...",
        "queue_check_existing_done": (
            "Existing-file check complete. Starting {count} remaining download(s)..."
        ),
        "queue_existing_filename": "Already exists in download folder: {filename}",
        "page_reload_retry": (
            "YouTube returned 'The page needs to be reloaded'. "
            "Waiting 2 seconds and retrying exactly once with a fresh extractor session..."
        ),
        "page_reload_status": "YouTube requested a page reload - retrying once...",
        "page_reload_recovered": "Retry after the reload error succeeded.",
        "page_reload_title": "YouTube player reload required",
        "page_reload_failed": (
            "YouTube still returned 'The page needs to be reloaded' after the retry. "
            "The batch was stopped to avoid repeating the same failure for the remaining videos.\n\n"
            "A fresh build updates yt-dlp + EJS together. If the error persists, "
            "try Authentication with a browser that is signed in to YouTube."
        ),
        "page_reload_log": (
            "'The page needs to be reloaded' persisted after one retry. "
            "Stopping the batch to avoid repeated requests."
        ),
        "stopped_reload_reason": (
            "Batch stopped because the YouTube player returned 'The page needs to be reloaded'"
        ),
    },
}


def resource_root() -> Path:
    """Return PyInstaller temp dir when frozen, otherwise source folder."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def runtime_paths():
    runtime_dir = resource_root() / "runtime"

    ffmpeg = runtime_dir / "ffmpeg.exe"
    ffprobe = runtime_dir / "ffprobe.exe"
    deno = runtime_dir / "deno.exe"
    aria2c = runtime_dir / "aria2c.exe"

    # Development fallback when running source directly.
    if not ffmpeg.exists():
        found = shutil.which("ffmpeg")
        if found:
            ffmpeg = Path(found)

    if not ffprobe.exists():
        found = shutil.which("ffprobe")
        if found:
            ffprobe = Path(found)

    if not deno.exists():
        found = shutil.which("deno")
        if found:
            deno = Path(found)

    if not aria2c.exists():
        found = shutil.which("aria2c")
        if found:
            aria2c = Path(found)

    return ffmpeg, ffprobe, deno, aria2c



class BrowserCookieError(RuntimeError):
    pass


def _chromium_browser_roots(browser_name):
    local = Path(os.getenv("LOCALAPPDATA", ""))
    if not local:
        return []

    roots = {
        "chrome": [
            local / "Google" / "Chrome" / "User Data",
            local / "Google" / "Chrome Beta" / "User Data",
            local / "Google" / "Chrome Dev" / "User Data",
            local / "Google" / "Chrome SxS" / "User Data",
        ],
        "edge": [
            local / "Microsoft" / "Edge" / "User Data",
            local / "Microsoft" / "Edge Beta" / "User Data",
            local / "Microsoft" / "Edge Dev" / "User Data",
            local / "Microsoft" / "Edge SxS" / "User Data",
        ],
        "brave": [
            local / "BraveSoftware" / "Brave-Browser" / "User Data",
            local / "BraveSoftware" / "Brave-Browser-Beta" / "User Data",
            local / "BraveSoftware" / "Brave-Browser-Nightly" / "User Data",
        ],
    }
    return roots.get(browser_name, [])


def _find_chromium_cookie_profile(browser_name):
    """Return the profile folder containing the newest Cookies DB."""
    matches = []

    for root in _chromium_browser_roots(browser_name):
        if not root.exists():
            continue

        candidates = [root]
        try:
            candidates.extend(
                child for child in root.iterdir()
                if child.is_dir()
                and (
                    child.name == "Default"
                    or child.name == "Guest Profile"
                    or child.name.startswith("Profile ")
                )
            )
        except OSError:
            pass

        for profile in candidates:
            for cookie_db in (
                profile / "Network" / "Cookies",
                profile / "Cookies",
            ):
                try:
                    if cookie_db.is_file():
                        matches.append((cookie_db.stat().st_mtime, profile))
                except OSError:
                    continue

    if not matches:
        return None

    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1]


def _find_firefox_cookie_profile():
    roots = [
        Path(os.getenv("APPDATA", "")) / "Mozilla" / "Firefox" / "Profiles",
        Path(os.getenv("LOCALAPPDATA", ""))
        / "Packages"
        / "Mozilla.Firefox_n80bbvh6b1yt2"
        / "LocalCache"
        / "Roaming"
        / "Mozilla"
        / "Firefox"
        / "Profiles",
    ]

    matches = []
    for root in roots:
        if not root.exists():
            continue
        try:
            for profile in root.iterdir():
                db = profile / "cookies.sqlite"
                if profile.is_dir() and db.is_file():
                    matches.append((db.stat().st_mtime, profile))
        except OSError:
            continue

    if not matches:
        return None

    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1]


def find_browser_cookie_profile(browser_name):
    if browser_name == "firefox":
        return _find_firefox_cookie_profile()
    if browser_name in {"chrome", "edge", "brave"}:
        return _find_chromium_cookie_profile(browser_name)
    return None


def validate_cookie_file(path_text):
    path = Path(path_text).expanduser()
    if not path.is_file():
        raise BrowserCookieError(f"cookie file not found: {path}")

    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            first_line = handle.readline().strip()
    except OSError as exc:
        raise BrowserCookieError(f"could not read cookie file: {exc}") from exc

    valid_headers = {
        "# Netscape HTTP Cookie File",
        "# HTTP Cookie File",
    }
    if first_line not in valid_headers:
        raise BrowserCookieError(
            "cookie file is not in Netscape/Mozilla cookie format"
        )

    return path

def load_settings():
    settings = DEFAULT_SETTINGS.copy()
    try:
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                settings.update(data)
    except Exception:
        pass
    return settings


def save_settings(settings):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


class YTDLPLogger:
    def __init__(self, app):
        self.app = app

    def debug(self, msg):
        if not msg or msg.startswith("[debug]"):
            return

        # yt-dlp writes a temporary Netscape cookie file for external
        # downloaders such as aria2c even when browser authentication is off.
        # It is an internal implementation detail and easily looks like a hang.
        if "Writing temporary cookies file to" in msg:
            return

        self.app.handle_ydl_message(msg)
        self.app.log(msg)

    def warning(self, msg):
        self.app.log("WARNING: " + msg)

    def error(self, msg):
        self.app.log("ERROR: " + msg)


class DownloaderApp(tk.Tk):
    def __init__(self):
        super().__init__()

        global _ACTIVE_DOWNLOADER_APP
        _ACTIVE_DOWNLOADER_APP = self

        self.title(f"YouTube Downloader - {APP_VERSION}")

        screen_w = max(800, self.winfo_screenwidth())
        screen_h = max(650, self.winfo_screenheight())

        initial_w = min(1220, max(820, int(screen_w * 0.88)))
        initial_h = min(860, max(640, int(screen_h * 0.86)))

        pos_x = max(0, (screen_w - initial_w) // 2)
        pos_y = max(0, (screen_h - initial_h) // 2)

        self.geometry(
            f"{initial_w}x{initial_h}+{pos_x}+{pos_y}"
        )
        self.minsize(720, 580)

        self._responsive_mode = None
        self._responsive_job = None

        self.settings = load_settings()
        self.language = self.settings.get("language", "vi")
        if self.language not in TRANSLATIONS:
            self.language = "vi"

        self.quality_var = tk.StringVar(
            value=str(self.settings.get("quality", "1080"))
        )
        self.container_var = tk.StringVar(
            value=str(self.settings.get("container", "MP4")).upper()
        )
        self.folder_var = tk.StringVar(
            value=self.settings.get(
                "download_folder",
                str(Path.home() / "Downloads"),
            )
        )

        self.auth_browser = str(
            self.settings.get("auth_browser", "none")
        ).lower()
        if self.auth_browser not in {
            "none", "chrome", "edge", "firefox", "brave", "cookie_file"
        }:
            self.auth_browser = "none"
        self.auth_var = tk.StringVar()
        self.cookie_file_var = tk.StringVar(
            value=str(self.settings.get("cookie_file", ""))
        )

        self.connections_var = tk.StringVar(
            value=str(self.settings.get("connections", "8"))
        )
        if self.connections_var.get() not in CONNECTION_VALUES:
            self.connections_var.set("8")

        (
            self.ffmpeg_path,
            self.ffprobe_path,
            self.deno_path,
            self.aria2c_path,
        ) = runtime_paths()

        self.is_downloading = False
        self.is_paused = False

        # When set, the download thread is allowed to continue.
        # Clearing it pauses at the next yt-dlp progress callback.
        self.download_gate = threading.Event()
        self.download_gate.set()

        self.config_lock = threading.Lock()
        self.active_config = {}
        self.config_editable = True
        self.suspended_child_pids = set()
        self.job_download_archive = set()
        self.job_completed_ids = set()
        self.aria2_disabled_for_job = False
        self.aria2_active = False
        self.aria2_received_data = False
        self.aria2_watchdog_token = 0
        self.aria2_start_timeout_seconds = 10

        self.queue_lock = threading.Lock()
        self.queue_items = []
        self.current_queue_index = None
        self.current_batch_position = 0
        self.current_batch_total = 0
        self.current_quality_text = ""
        self.current_container_text = ""
        self.current_runtime_skip_state = None
        self.current_runtime_skip_reason = ""

        self.speed_lock = threading.Lock()
        self.speed_samples = []
        self.speed_transfer_key = None
        self.speed_window_seconds = 4.0

        # Worker threads never push high-frequency Tk events directly.
        # They only update these buffers; the Tk main loop flushes them at
        # a fixed 200 ms cadence (~5 FPS).
        self.ui_state_lock = threading.Lock()
        self.ui_refresh_interval_ms = 200
        self.ui_refresh_running = True
        self.pending_status_text = None
        self.pending_current_video_text = None
        self.pending_progress_ui = None
        self.pending_queue_focus = None
        self.pending_log_lines = deque(maxlen=6000)
        self.dirty_queue_indices = set()
        self.queue_summary_dirty = True
        self.log_max_lines = 2500

        self._save_job = None

        self._build_ui()

        self.quality_var.trace_add("write", self._schedule_save)
        self.container_var.trace_add("write", self._schedule_save)
        self.folder_var.trace_add("write", self._schedule_save)
        self.auth_var.trace_add("write", self._on_auth_display_changed)
        self.cookie_file_var.trace_add("write", self._schedule_save)
        self.connections_var.trace_add("write", self._schedule_save)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Configure>", self._on_window_configure)
        self.after(
            80,
            lambda: self._apply_responsive_layout(force=True),
        )
        self.after(150, self._check_runtime)
        self.after(self.ui_refresh_interval_ms, self._ui_refresh_tick)

    def tr(self, key, **kwargs):
        value = TRANSLATIONS[self.language][key]
        return value.format(**kwargs) if kwargs else value

    def _build_ui(self):
        outer = ttk.Frame(self, padding=14)
        outer.pack(fill="both", expand=True)

        top_bar = ttk.Frame(outer)
        top_bar.pack(fill="x", pady=(0, 8))

        self.lang_btn = ttk.Button(
            top_bar,
            text=self.tr("lang_button"),
            width=6,
            command=self._toggle_language,
        )
        self.lang_btn.pack(side="right")

        self.config_frame = ttk.LabelFrame(
            outer,
            text=self.tr("config"),
            padding=10,
        )
        self.config_frame.pack(fill="x")

        self.quality_label = ttk.Label(
            self.config_frame,
            text=self.tr("quality"),
        )
        self.quality_label.grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=4
        )

        self.quality_box = ttk.Combobox(
            self.config_frame,
            textvariable=self.quality_var,
            values=QUALITY_VALUES,
            state="readonly",
            width=12,
        )
        self.quality_box.grid(row=0, column=1, sticky="w", pady=4)

        self.container_label = ttk.Label(
            self.config_frame,
            text=self.tr("file_ext"),
        )
        self.container_label.grid(
            row=0, column=2, sticky="w", padx=(18, 8), pady=4
        )

        self.container_box = ttk.Combobox(
            self.config_frame,
            textvariable=self.container_var,
            values=CONTAINER_VALUES,
            state="readonly",
            width=12,
        )
        self.container_box.grid(row=0, column=3, sticky="w", pady=4)

        self.folder_label = ttk.Label(
            self.config_frame,
            text=self.tr("download_folder"),
        )
        self.folder_label.grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=4
        )

        self.folder_entry = ttk.Entry(
            self.config_frame,
            textvariable=self.folder_var,
        )
        self.folder_entry.grid(
            row=1, column=1, columnspan=5, sticky="ew", pady=4
        )

        self.browse_btn = ttk.Button(
            self.config_frame,
            text=self.tr("choose_folder"),
            command=self._choose_folder,
        )
        self.browse_btn.grid(row=1, column=6, padx=(8, 0), pady=4)

        self.config_frame.columnconfigure(1, weight=1)
        self.config_frame.columnconfigure(3, weight=0)

        self.connections_label = ttk.Label(
            self.config_frame,
            text=self.tr("connections"),
        )
        self.connections_label.grid(
            row=0, column=4, sticky="w", padx=(18, 8), pady=4
        )

        self.connections_box = ttk.Combobox(
            self.config_frame,
            textvariable=self.connections_var,
            values=CONNECTION_VALUES,
            state="readonly",
            width=7,
        )
        self.connections_box.grid(
            row=0, column=5, sticky="w", pady=4
        )

        self.connections_hint_label = ttk.Label(
            self.config_frame,
            text=self.tr("connections_hint"),
        )
        self.connections_hint_label.grid(
            row=0, column=6, sticky="w", padx=(6, 0), pady=4
        )

        self.auth_label = ttk.Label(
            self.config_frame,
            text=self.tr("authentication"),
        )
        self.auth_label.grid(
            row=2, column=0, sticky="w", padx=(0, 8), pady=4
        )

        self.auth_box = ttk.Combobox(
            self.config_frame,
            textvariable=self.auth_var,
            state="readonly",
            width=18,
        )
        self.auth_box.grid(
            row=2, column=1, sticky="w", pady=4
        )

        self.cookie_file_label = ttk.Label(
            self.config_frame,
            text=self.tr("cookie_file"),
        )
        self.cookie_file_label.grid(
            row=3, column=0, sticky="w", padx=(0, 8), pady=4
        )

        self.cookie_file_entry = ttk.Entry(
            self.config_frame,
            textvariable=self.cookie_file_var,
        )
        self.cookie_file_entry.grid(
            row=3, column=1, columnspan=3, sticky="ew", pady=4
        )

        self.cookie_file_btn = ttk.Button(
            self.config_frame,
            text=self.tr("choose_cookie_file"),
            command=self._choose_cookie_file,
        )
        self.cookie_file_btn.grid(
            row=3, column=4, padx=(8, 0), pady=4
        )

        self.runtime_label = ttk.Label(
            self.config_frame,
            text=self.tr("checking_runtime"),
        )
        self.runtime_label.grid(
            row=4, column=0, columnspan=5, sticky="w", pady=(6, 0)
        )

        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill="both", expand=True, pady=(12, 0))

        self.single_tab = ttk.Frame(self.notebook, padding=12)
        self.multi_tab = ttk.Frame(self.notebook, padding=12)
        self.queue_tab = ttk.Frame(self.notebook, padding=12)

        self.notebook.add(self.single_tab, text=self.tr("single_tab"))
        self.notebook.add(self.multi_tab, text=self.tr("multi_tab"))
        self.notebook.add(self.queue_tab, text=self.tr("queue_tab"))

        self.youtube_label = ttk.Label(
            self.single_tab,
            text=self.tr("youtube_link"),
        )
        self.youtube_label.pack(anchor="w")

        self.single_url = ttk.Entry(self.single_tab)
        self.single_url.pack(fill="x", pady=(6, 10))
        self.single_url.bind("<Return>", lambda _e: self._download_single())

        self.single_btn = ttk.Button(
            self.single_tab,
            text=self.tr("download_video"),
            command=self._download_single,
            state="disabled",
        )
        self.single_btn.pack(anchor="e")

        self.multi_hint_label = ttk.Label(
            self.multi_tab,
            text=self.tr("multi_hint"),
        )
        self.multi_hint_label.pack(anchor="w")

        self.multi_urls = tk.Text(self.multi_tab, height=9, wrap="word")
        self.multi_urls.pack(fill="both", expand=True, pady=(6, 10))

        self.multi_btn = ttk.Button(
            self.multi_tab,
            text=self.tr("download_all"),
            command=self._download_multiple,
            state="disabled",
        )
        self.multi_btn.pack(anchor="e")

        self.queue_summary_var = tk.StringVar(value="")
        self.queue_summary_label = ttk.Label(
            self.queue_tab,
            textvariable=self.queue_summary_var,
        )
        self.queue_summary_label.pack(anchor="w", pady=(0, 8))

        queue_table_frame = ttk.Frame(self.queue_tab)
        queue_table_frame.pack(fill="both", expand=True)

        self.queue_tree = ttk.Treeview(
            queue_table_frame,
            columns=("no", "title", "status", "reason"),
            show="headings",
            height=11,
        )
        self.queue_tree.heading("no", text=self.tr("queue_no"))
        self.queue_tree.heading("title", text=self.tr("queue_title"))
        self.queue_tree.heading("status", text=self.tr("queue_status"))
        self.queue_tree.heading("reason", text=self.tr("queue_reason"))

        # Fixed widths intentionally exceed the visible area so the
        # horizontal scrollbar can always be used for long titles/errors.
        self.queue_tree.column("no", width=60, minwidth=55, stretch=False, anchor="center")
        self.queue_tree.column("title", width=560, minwidth=320, stretch=False)
        self.queue_tree.column("status", width=170, minwidth=130, stretch=False)
        self.queue_tree.column("reason", width=560, minwidth=300, stretch=False)

        queue_scroll_y = ttk.Scrollbar(
            queue_table_frame,
            orient="vertical",
            command=self.queue_tree.yview,
        )
        queue_scroll_x = ttk.Scrollbar(
            queue_table_frame,
            orient="horizontal",
            command=self.queue_tree.xview,
        )
        self.queue_tree.configure(
            yscrollcommand=queue_scroll_y.set,
            xscrollcommand=queue_scroll_x.set,
        )

        self.queue_tree.grid(row=0, column=0, sticky="nsew")
        queue_scroll_y.grid(row=0, column=1, sticky="ns")
        queue_scroll_x.grid(row=1, column=0, sticky="ew")
        queue_table_frame.rowconfigure(0, weight=1)
        queue_table_frame.columnconfigure(0, weight=1)

        queue_controls = ttk.Frame(self.queue_tab)
        queue_controls.pack(fill="x", pady=(8, 0))

        self.queue_remove_btn = ttk.Button(
            queue_controls,
            text=self.tr("queue_remove"),
            command=self._remove_selected_queue_items,
        )
        self.queue_remove_btn.pack(side="right")

        self.progress_frame = ttk.LabelFrame(
            outer,
            text=self.tr("progress"),
            padding=10,
        )
        self.progress_frame.pack(fill="x", pady=(12, 0))

        self.progress_var = tk.DoubleVar(value=0)
        self.progress = ttk.Progressbar(
            self.progress_frame,
            maximum=100,
            variable=self.progress_var,
        )
        self.progress.pack(fill="x")

        self.progress_text = ttk.Label(self.progress_frame, text="0%")
        self.progress_text.pack(anchor="w", pady=(4, 0))

        self.status_var = tk.StringVar(value=self.tr("starting"))
        ttk.Label(self.progress_frame, textvariable=self.status_var).pack(
            anchor="w", pady=(3, 0)
        )

        self.current_video_var = tk.StringVar(
            value=self.tr("current_video_none")
        )
        self.current_video_label = ttk.Label(
            self.progress_frame,
            textvariable=self.current_video_var,
            wraplength=800,
        )
        self.current_video_label.pack(anchor="w", fill="x", pady=(3, 0))

        self.pause_btn = ttk.Button(
            self.progress_frame,
            text=self.tr("pause"),
            command=self._toggle_pause,
            state="disabled",
        )
        self.pause_btn.pack(anchor="e", pady=(6, 0))

        self.log_frame = ttk.LabelFrame(
            outer,
            text=self.tr("log"),
            padding=8,
        )
        self.log_frame.pack(fill="both", expand=True, pady=(12, 0))

        self.log_text = tk.Text(
            self.log_frame,
            height=8,
            wrap="word",
            state="disabled",
        )
        self.log_text.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(
            self.log_frame,
            orient="vertical",
            command=self.log_text.yview,
        )
        scrollbar.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=scrollbar.set)

        self._refresh_language()

    def _on_window_configure(self, event):
        if event.widget is not self:
            return

        if self._responsive_job is not None:
            try:
                self.after_cancel(self._responsive_job)
            except Exception:
                pass

        # Debounce resize events; Windows can emit many Configure events while
        # the user drags a window edge.
        self._responsive_job = self.after(
            90,
            self._apply_responsive_layout,
        )

    def _apply_responsive_layout(self, force=False):
        self._responsive_job = None

        try:
            width = max(1, self.winfo_width())
            height = max(1, self.winfo_height())
        except tk.TclError:
            return

        mode = "compact" if width < 980 else "wide"

        if force or mode != self._responsive_mode:
            self._responsive_mode = mode

            for column in range(7):
                self.config_frame.columnconfigure(
                    column,
                    weight=0,
                    minsize=0,
                )

            if mode == "wide":
                layout = [
                    (self.quality_label, 0, 0, 1, "w", (0, 8)),
                    (self.quality_box, 0, 1, 1, "w", 0),
                    (self.container_label, 0, 2, 1, "w", (18, 8)),
                    (self.container_box, 0, 3, 1, "w", 0),
                    (self.connections_label, 0, 4, 1, "w", (18, 8)),
                    (self.connections_box, 0, 5, 1, "w", 0),
                    (self.connections_hint_label, 0, 6, 1, "w", (6, 0)),

                    (self.folder_label, 1, 0, 1, "w", (0, 8)),
                    (self.folder_entry, 1, 1, 5, "ew", 0),
                    (self.browse_btn, 1, 6, 1, "e", (8, 0)),

                    (self.auth_label, 2, 0, 1, "w", (0, 8)),
                    (self.auth_box, 2, 1, 1, "w", 0),

                    (self.cookie_file_label, 3, 0, 1, "w", (0, 8)),
                    (self.cookie_file_entry, 3, 1, 4, "ew", 0),
                    (self.cookie_file_btn, 3, 5, 2, "e", (8, 0)),

                    (self.runtime_label, 4, 0, 7, "w", 0),
                ]

                self.config_frame.columnconfigure(1, weight=1)

            else:
                layout = [
                    (self.quality_label, 0, 0, 1, "w", (0, 8)),
                    (self.quality_box, 0, 1, 1, "ew", 0),
                    (self.container_label, 0, 2, 1, "w", (14, 8)),
                    (self.container_box, 0, 3, 1, "ew", 0),

                    (self.connections_label, 1, 0, 1, "w", (0, 8)),
                    (self.connections_box, 1, 1, 1, "w", 0),
                    (self.connections_hint_label, 1, 2, 2, "w", (14, 0)),

                    (self.folder_label, 2, 0, 1, "w", (0, 8)),
                    (self.folder_entry, 2, 1, 2, "ew", 0),
                    (self.browse_btn, 2, 3, 1, "e", (8, 0)),

                    (self.auth_label, 3, 0, 1, "w", (0, 8)),
                    (self.auth_box, 3, 1, 1, "ew", 0),

                    (self.cookie_file_label, 4, 0, 1, "w", (0, 8)),
                    (self.cookie_file_entry, 4, 1, 2, "ew", 0),
                    (self.cookie_file_btn, 4, 3, 1, "e", (8, 0)),

                    (self.runtime_label, 5, 0, 4, "w", 0),
                ]

                self.config_frame.columnconfigure(1, weight=1)
                self.config_frame.columnconfigure(3, weight=1)

            for widget, row, column, span, sticky, padx in layout:
                widget.grid_configure(
                    row=row,
                    column=column,
                    columnspan=span,
                    sticky=sticky,
                    padx=padx,
                    pady=(
                        (6, 0)
                        if widget is self.runtime_label
                        else 4
                    ),
                )

        # Current title wraps to the available window width.
        content_width = max(500, width - 80)
        self.current_video_label.configure(
            wraplength=max(380, content_width - 20)
        )

        # Make the queue useful both maximized and on smaller screens.
        if mode == "wide":
            table_width = max(850, content_width - 30)
            fixed_width = 60 + 170
            flexible = max(650, table_width - fixed_width)

            title_width = max(330, int(flexible * 0.46))
            reason_width = max(360, flexible - title_width)

            self.queue_tree.column(
                "title",
                width=title_width,
                minwidth=280,
                stretch=True,
            )
            self.queue_tree.column(
                "reason",
                width=reason_width,
                minwidth=320,
                stretch=True,
            )
        else:
            # Keep real content width and rely on the existing horizontal
            # scrollbar instead of squeezing long titles/errors unreadably.
            self.queue_tree.column(
                "title",
                width=430,
                minwidth=300,
                stretch=False,
            )
            self.queue_tree.column(
                "reason",
                width=520,
                minwidth=320,
                stretch=False,
            )

        # On short screens reduce requested row counts; both widgets still use
        # fill/expand and can grow immediately when the window becomes taller.
        if height < 700:
            self.queue_tree.configure(height=7)
            self.log_text.configure(height=5)
        else:
            self.queue_tree.configure(height=11)
            self.log_text.configure(height=8)

    def _auth_labels(self):
        return {
            "none": self.tr("auth_none"),
            "chrome": self.tr("auth_chrome"),
            "edge": self.tr("auth_edge"),
            "firefox": self.tr("auth_firefox"),
            "brave": self.tr("auth_brave"),
            "cookie_file": self.tr("auth_cookie_file"),
        }

    def _refresh_auth_box(self):
        labels = self._auth_labels()
        values = [
            labels["none"],
            labels["chrome"],
            labels["edge"],
            labels["firefox"],
            labels["brave"],
            labels["cookie_file"],
        ]
        self.auth_box.configure(values=values)
        self.auth_var.set(labels.get(self.auth_browser, labels["none"]))

    def _on_auth_display_changed(self, *_):
        if not hasattr(self, "auth_box"):
            return

        display = self.auth_var.get()
        reverse = {
            label: key
            for key, label in self._auth_labels().items()
        }
        if display in reverse:
            self.auth_browser = reverse[display]
            self._refresh_cookie_file_controls()
            self._schedule_save()

    def _refresh_cookie_file_controls(self):
        enabled = self.config_editable and self.auth_browser == "cookie_file"
        state = "normal" if enabled else "disabled"
        self.cookie_file_entry.configure(state=state)
        self.cookie_file_btn.configure(state=state)

    def _choose_cookie_file(self):
        selected = filedialog.askopenfilename(
            title=self.tr("choose_cookie_file"),
            filetypes=[
                ("Cookies.txt", "*.txt"),
                ("All files", "*.*"),
            ],
            initialdir=(
                str(Path(self.cookie_file_var.get()).parent)
                if self.cookie_file_var.get().strip()
                else str(Path.home())
            ),
        )
        if selected:
            self.cookie_file_var.set(selected)

    def _toggle_language(self):
        self.language = "en" if self.language == "vi" else "vi"
        self.settings["language"] = self.language
        self.settings["auth_browser"] = self.auth_browser
        self.settings["cookie_file"] = self.cookie_file_var.get().strip()
        self.settings["connections"] = self.connections_var.get()
        self._save_settings()
        self._refresh_language()

    def _refresh_language(self):
        self.title(f"{self.tr('window_title')} - {APP_VERSION}")
        self.lang_btn.configure(text=self.tr("lang_button"))
        self.config_frame.configure(text=self.tr("config"))
        self.quality_label.configure(text=self.tr("quality"))
        self.container_label.configure(text=self.tr("file_ext"))
        self.connections_label.configure(text=self.tr("connections"))
        self.connections_hint_label.configure(text=self.tr("connections_hint"))
        self.folder_label.configure(text=self.tr("download_folder"))
        self.browse_btn.configure(text=self.tr("choose_folder"))
        self.auth_label.configure(text=self.tr("authentication"))
        self.cookie_file_label.configure(text=self.tr("cookie_file"))
        self.cookie_file_btn.configure(text=self.tr("choose_cookie_file"))
        self._refresh_auth_box()
        self._refresh_cookie_file_controls()
        self.notebook.tab(self.single_tab, text=self.tr("single_tab"))
        self.notebook.tab(self.multi_tab, text=self.tr("multi_tab"))
        self.notebook.tab(self.queue_tab, text=self.tr("queue_tab"))
        self.queue_tree.heading("no", text=self.tr("queue_no"))
        self.queue_tree.heading("title", text=self.tr("queue_title"))
        self.queue_tree.heading("status", text=self.tr("queue_status"))
        self.queue_tree.heading("reason", text=self.tr("queue_reason"))
        self.queue_remove_btn.configure(text=self.tr("queue_remove"))
        self.youtube_label.configure(text=self.tr("youtube_link"))
        self.single_btn.configure(text=self.tr("download_video"))
        self.multi_hint_label.configure(text=self.tr("multi_hint"))
        self.multi_btn.configure(text=self.tr("download_all"))
        self.progress_frame.configure(text=self.tr("progress"))
        self.log_frame.configure(text=self.tr("log"))
        self.pause_btn.configure(
            text=self.tr("resume") if self.is_paused else self.tr("pause")
        )
        self._render_all_queue_rows()

        if self.current_queue_index is None:
            self.current_video_var.set(self.tr("current_video_none"))
        else:
            with self.queue_lock:
                current_item = (
                    dict(self.queue_items[self.current_queue_index])
                    if 0 <= self.current_queue_index < len(self.queue_items)
                    else None
                )
            if current_item:
                title = current_item.get("title") or self.tr("queue_unknown_title")
                self.current_video_var.set(self.tr("current_video", title=title))

        # Refresh status labels based on current runtime state when possible.
        missing = []
        if not self.ffmpeg_path.exists():
            missing.append("ffmpeg.exe")
        if not self.ffprobe_path.exists():
            missing.append("ffprobe.exe")
        if not self.deno_path.exists():
            missing.append("deno.exe")
        if not self.aria2c_path.exists():
            missing.append("aria2c.exe")

        if missing:
            self.runtime_label.configure(
                text=self.tr("runtime_missing", items=", ".join(missing))
            )
        else:
            self.runtime_label.configure(text=self.tr("runtime_ready"))

    def _check_runtime(self):
        missing = []

        if not self.ffmpeg_path.exists():
            missing.append("ffmpeg.exe")
        if not self.ffprobe_path.exists():
            missing.append("ffprobe.exe")
        if not self.deno_path.exists():
            missing.append("deno.exe")
        if not self.aria2c_path.exists():
            missing.append("aria2c.exe")

        if missing:
            self.runtime_label.configure(
                text=self.tr("runtime_missing", items=", ".join(missing))
            )
            self.status_var.set(self.tr("not_ready"))

            messagebox.showerror(
                self.tr("missing_runtime_title"),
                self.tr("missing_runtime_msg", items="\n".join(missing)),
            )
            return

        self.runtime_label.configure(text=self.tr("runtime_ready"))
        self.status_var.set(self.tr("ready"))
        self._set_download_buttons(True)

        self.log(f"yt-dlp: {getattr(yt_dlp.version, '__version__', 'unknown')}")
        self.log(f"FFmpeg: {self.ffmpeg_path}")
        self.log(f"FFprobe: {self.ffprobe_path}")
        self.log(f"Deno: {self.deno_path}")
        self.log(f"aria2c: {self.aria2c_path}")

    def _schedule_save(self, *_):
        if self._save_job:
            try:
                self.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.after(400, self._save_settings)

    def _save_settings(self):
        self._save_job = None
        self.settings["quality"] = self.quality_var.get()
        self.settings["container"] = self.container_var.get()
        self.settings["download_folder"] = self.folder_var.get().strip()
        self.settings["language"] = self.language
        self.settings["auth_browser"] = self.auth_browser
        self.settings["cookie_file"] = self.cookie_file_var.get().strip()
        self.settings["connections"] = self.connections_var.get()

        try:
            save_settings(self.settings)
        except Exception as exc:
            self.log(self.tr("config_save_error", error=exc))

    def _on_close(self):
        global _ACTIVE_DOWNLOADER_APP
        _ACTIVE_DOWNLOADER_APP = None
        self.ui_refresh_running = False
        self._save_settings()
        self.destroy()

    def _choose_folder(self):
        selected = filedialog.askdirectory(
            initialdir=self.folder_var.get() or str(Path.home())
        )
        if selected:
            self.folder_var.set(selected)

    def log(self, message):
        if not message:
            return

        with self.ui_state_lock:
            self.pending_log_lines.append(str(message))

    def _append_log(self, message):
        # Compatibility helper for any UI-thread caller.
        self._append_log_batch([message])

    def _append_log_batch(self, messages):
        if not messages or not hasattr(self, "log_text"):
            return

        payload_parts = []
        for message in messages:
            if message is None:
                continue
            payload_parts.append(str(message).rstrip("\n"))

        if not payload_parts:
            return

        payload = "\n".join(payload_parts) + "\n"

        self.log_text.configure(state="normal")
        self.log_text.insert("end", payload)

        # Keep the Text widget bounded so a long batch cannot grow the Tk
        # text buffer indefinitely.
        try:
            line_count = int(self.log_text.index("end-1c").split(".")[0])
            if line_count > self.log_max_lines:
                excess = line_count - self.log_max_lines
                self.log_text.delete("1.0", f"{excess + 1}.0")
        except (tk.TclError, ValueError):
            pass

        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def set_status(self, message):
        with self.ui_state_lock:
            self.pending_status_text = str(message)

    def _set_current_video_text(self, message):
        with self.ui_state_lock:
            self.pending_current_video_text = str(message)

    def _set_progress_ui(self, *, percent=None, text=None):
        with self.ui_state_lock:
            self.pending_progress_ui = {
                "percent": percent,
                "text": text,
            }

    def _request_queue_focus(self, queue_index):
        with self.ui_state_lock:
            self.pending_queue_focus = queue_index

    def _mark_queue_dirty(self, queue_index, *, summary=False):
        with self.ui_state_lock:
            self.dirty_queue_indices.add(queue_index)
            if summary:
                self.queue_summary_dirty = True

    def _mark_queue_summary_dirty(self):
        with self.ui_state_lock:
            self.queue_summary_dirty = True

    def _ui_refresh_tick(self):
        """
        Flush worker-thread state to Tk at a fixed cadence.

        This prevents progress hooks, fragment downloads and verbose yt-dlp
        logging from creating thousands of queued `after(0, ...)` callbacks.
        """
        if not self.ui_refresh_running:
            return

        with self.ui_state_lock:
            status_text = self.pending_status_text
            self.pending_status_text = None

            current_video_text = self.pending_current_video_text
            self.pending_current_video_text = None

            progress_ui = self.pending_progress_ui
            self.pending_progress_ui = None

            queue_focus = self.pending_queue_focus
            self.pending_queue_focus = None

            dirty_queue = sorted(self.dirty_queue_indices)
            self.dirty_queue_indices.clear()

            summary_dirty = self.queue_summary_dirty
            self.queue_summary_dirty = False

            logs = list(self.pending_log_lines)
            self.pending_log_lines.clear()

        try:
            if status_text is not None:
                self.status_var.set(status_text)

            if current_video_text is not None:
                self.current_video_var.set(current_video_text)

            if progress_ui is not None:
                percent = progress_ui.get("percent")
                display_text = progress_ui.get("text")

                if percent is not None:
                    self.progress_var.set(percent)
                if display_text is not None:
                    self.progress_text.configure(text=display_text)

            for queue_index in dirty_queue:
                self._queue_render_row(queue_index)

            if summary_dirty:
                self._update_queue_summary()

            if queue_focus is not None:
                try:
                    with self.queue_lock:
                        if 0 <= queue_focus < len(self.queue_items):
                            iid = self.queue_items[queue_focus]["iid"]
                        else:
                            iid = None

                    if iid and self.queue_tree.exists(iid):
                        self.queue_tree.selection_set(iid)
                        self.queue_tree.focus(iid)
                        self.queue_tree.see(iid)
                except (tk.TclError, IndexError):
                    pass

            if logs:
                self._append_log_batch(logs)

        finally:
            if self.ui_refresh_running:
                self.after(
                    self.ui_refresh_interval_ms,
                    self._ui_refresh_tick,
                )


    def _set_download_buttons(self, enabled):
        state = "normal" if enabled else "disabled"
        self.single_btn.configure(state=state)
        self.multi_btn.configure(state=state)

    def _set_config_enabled(self, enabled):
        """Enable settings normally and while paused; lock them while transferring."""
        self.config_editable = enabled
        if enabled:
            self.quality_box.configure(state="readonly")
            self.container_box.configure(state="readonly")
            self.folder_entry.configure(state="normal")
            self.browse_btn.configure(state="normal")
            self.auth_box.configure(state="readonly")
            self.connections_box.configure(state="readonly")
        else:
            self.quality_box.configure(state="disabled")
            self.container_box.configure(state="disabled")
            self.folder_entry.configure(state="disabled")
            self.browse_btn.configure(state="disabled")
            self.auth_box.configure(state="disabled")
            self.connections_box.configure(state="disabled")
        self._refresh_cookie_file_controls()

    def _set_pause_enabled(self, enabled):
        self.pause_btn.configure(state="normal" if enabled else "disabled")

    def _capture_ui_config(self):
        return {
            "folder": self.folder_var.get().strip(),
            "quality": self.quality_var.get(),
            "container": self.container_var.get().lower(),
            "auth_browser": self.auth_browser,
            "cookie_file": self.cookie_file_var.get().strip(),
            "connections": int(self.connections_var.get()),
        }

    def _validate_ui_config(self, config):
        folder = config["folder"]
        if not folder:
            messagebox.showwarning(
                self.tr("missing_folder_title"),
                self.tr("missing_folder"),
            )
            return False
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            messagebox.showerror(self.tr("folder_error"), str(exc))
            return False

        if config["auth_browser"] == "cookie_file":
            if not config["cookie_file"]:
                messagebox.showwarning(
                    self.tr("cookie_file_missing_title"),
                    self.tr("cookie_file_missing"),
                )
                return False
            try:
                validate_cookie_file(config["cookie_file"])
            except BrowserCookieError as exc:
                message = str(exc).lower()
                if "netscape/mozilla" in message:
                    messagebox.showerror(
                        self.tr("cookie_file_invalid_title"),
                        self.tr("cookie_file_invalid"),
                    )
                else:
                    messagebox.showerror(
                        self.tr("cookie_file_missing_title"),
                        self.tr("cookie_file_missing"),
                    )
                return False
        return True

    def _set_active_config(self, config):
        with self.config_lock:
            self.active_config = dict(config)

    def _get_active_config(self):
        with self.config_lock:
            return dict(self.active_config)

    def _suspend_download_children(self):
        """Suspend aria2c/ffmpeg child processes when Pause is pressed."""
        targets = {"aria2c.exe", "aria2c", "ffmpeg.exe", "ffmpeg"}
        suspended = set()
        try:
            current = psutil.Process(os.getpid())
            for child in current.children(recursive=True):
                try:
                    if child.name().lower() in targets:
                        child.suspend()
                        suspended.add(child.pid)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

        self.suspended_child_pids.update(suspended)

    def _resume_download_children(self):
        pids = list(self.suspended_child_pids)
        self.suspended_child_pids.clear()
        for pid in pids:
            try:
                psutil.Process(pid).resume()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

    def _toggle_pause(self):
        if not self.is_downloading:
            return

        if self.is_paused:
            config = self._capture_ui_config()
            if not self._validate_ui_config(config):
                return

            self._set_active_config(config)
            self._save_settings()
            self._set_config_enabled(False)

            self.is_paused = False
            self._reset_speed_estimator()
            if self.current_queue_index is not None:
                self._queue_update(
                    self.current_queue_index,
                    state="downloading",
                )
            self._resume_download_children()
            self.download_gate.set()
            self.pause_btn.configure(text=self.tr("pause"))
            self.set_status(self.tr("resume_settings"))
            self.log(self.tr("resume_log"))
            self.log(self.tr("resume_settings"))
        else:
            self.is_paused = True
            self._reset_speed_estimator()
            if self.current_queue_index is not None:
                self._queue_update(
                    self.current_queue_index,
                    state="paused",
                )
            self.download_gate.clear()
            self._suspend_download_children()
            self._set_config_enabled(True)
            self.pause_btn.configure(text=self.tr("resume"))
            self.set_status(self.tr("pause_editable"))
            self._set_progress_ui(
                percent=None,
                text=self.tr("waiting_paused"),
            )
            self.log(self.tr("pause_log"))
            self.log(self.tr("pause_editable"))

    def _wait_if_paused(self):
        # This blocks only the background download thread, never the Tk UI.
        self.download_gate.wait()

    @staticmethod
    def _youtube_video_key(url):
        """
        Normalize common YouTube URL forms to the 11-character video ID.
        Fallback to the full URL for unsupported/unknown URL shapes.
        """
        try:
            parsed = urlparse(url.strip())
            host = parsed.netloc.lower().split(":")[0]
            path = parsed.path.strip("/")

            if host in {"youtu.be", "www.youtu.be"}:
                video_id = path.split("/", 1)[0]
                if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
                    return f"youtube:{video_id}"

            if host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
                if path == "watch":
                    video_id = (parse_qs(parsed.query).get("v") or [""])[0]
                    if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
                        return f"youtube:{video_id}"

                parts = path.split("/")
                if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live"}:
                    video_id = parts[1]
                    if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
                        return f"youtube:{video_id}"
        except Exception:
            pass

        return f"url:{url.strip()}"

    def _queue_state_text(self, state):
        mapping = {
            "pending": "queue_pending",
            "extracting": "queue_extracting",
            "downloading": "queue_downloading",
            "processing": "queue_processing",
            "done": "queue_done",
            "skip_duplicate": "queue_skip_duplicate",
            "skip_existing": "queue_skip_existing",
            "error": "queue_error",
            "not_run": "queue_not_run",
            "paused": "queue_paused",
        }
        return self.tr(mapping.get(state, "queue_pending"))

    def _queue_reason_text(self, item):
        reason_code = item.get("reason_code") or ""
        reason = item.get("reason") or ""

        if reason_code == "duplicate":
            return self.tr(
                "duplicate_reason",
                index=item.get("duplicate_of", 0) + 1,
            )
        if reason_code == "existing":
            return reason or self.tr("existing_reason")
        if reason_code == "stopped_antibot":
            return self.tr("stopped_antibot_reason")
        if reason_code == "stopped_cookie":
            return self.tr("stopped_cookie_reason")
        if reason_code == "stopped_reload":
            return self.tr("stopped_reload_reason")
        return reason

    def _queue_display_title(self, item):
        return item.get("title") or self.tr("queue_unknown_title")

    def _queue_render_row(self, queue_index):
        if not hasattr(self, "queue_tree"):
            return

        with self.queue_lock:
            if not (0 <= queue_index < len(self.queue_items)):
                return
            item = dict(self.queue_items[queue_index])

        iid = item["iid"]

        if item.get("removed"):
            try:
                if self.queue_tree.exists(iid):
                    self.queue_tree.delete(iid)
            except tk.TclError:
                pass
            return

        # Renumber visible rows after removals.
        with self.queue_lock:
            visible_no = sum(
                1
                for idx, other in enumerate(self.queue_items)
                if idx <= queue_index and not other.get("removed")
            )

        values = (
            visible_no,
            self._queue_display_title(item),
            self._queue_state_text(item.get("state", "pending")),
            self._queue_reason_text(item),
        )

        try:
            if self.queue_tree.exists(iid):
                self.queue_tree.item(iid, values=values)
        except tk.TclError:
            pass

    def _render_all_queue_rows(self):
        if not hasattr(self, "queue_tree"):
            return
        with self.queue_lock:
            indices = list(range(len(self.queue_items)))
        for queue_index in indices:
            self._queue_render_row(queue_index)
        self._update_queue_summary()

    def _update_queue_summary(self):
        if not hasattr(self, "queue_summary_var"):
            return

        with self.queue_lock:
            items = [
                dict(item)
                for item in self.queue_items
                if not item.get("removed")
            ]

        total = len(items)
        done = sum(1 for item in items if item.get("state") == "done")
        active = sum(
            1
            for item in items
            if item.get("state") in {
                "extracting",
                "downloading",
                "processing",
                "paused",
            }
        )
        skipped = sum(
            1
            for item in items
            if item.get("state") in {"skip_duplicate", "skip_existing"}
        )
        failed = sum(1 for item in items if item.get("state") == "error")

        self.queue_summary_var.set(
            self.tr(
                "queue_summary",
                total=total,
                done=done,
                active=active,
                skipped=skipped,
                failed=failed,
            )
        )

    def _queue_update(
        self,
        queue_index,
        *,
        title=None,
        state=None,
        reason=None,
        reason_code=None,
    ):
        changed_indices = set()
        summary_changed = False

        with self.queue_lock:
            if not (0 <= queue_index < len(self.queue_items)):
                return

            item = self.queue_items[queue_index]
            key = item.get("key")

            if title:
                title = str(title)
                if item.get("title") != title:
                    item["title"] = title
                    changed_indices.add(queue_index)

                if key:
                    for idx, other in enumerate(self.queue_items):
                        if idx == queue_index or other.get("key") != key:
                            continue
                        if other.get("title") != title:
                            other["title"] = title
                            changed_indices.add(idx)

            if state is not None and item.get("state") != state:
                item["state"] = state
                changed_indices.add(queue_index)
                summary_changed = True

            if reason is not None:
                reason = str(reason)
                if item.get("reason") != reason:
                    item["reason"] = reason
                    changed_indices.add(queue_index)

            if (
                reason_code is not None
                and item.get("reason_code") != reason_code
            ):
                item["reason_code"] = reason_code
                changed_indices.add(queue_index)

        for idx in changed_indices:
            self._mark_queue_dirty(
                idx,
                summary=summary_changed and idx == queue_index,
            )


    def _prepare_queue(self, urls):
        if hasattr(self, "queue_tree"):
            for iid in self.queue_tree.get_children():
                self.queue_tree.delete(iid)

        queue_items = []
        seen = {}
        active_indices = []

        for index, url in enumerate(urls):
            key = self._youtube_video_key(url)
            state = "pending"
            reason_code = ""
            duplicate_of = None

            if key in seen:
                state = "skip_duplicate"
                reason_code = "duplicate"
                duplicate_of = seen[key]
            else:
                seen[key] = index
                active_indices.append(index)

            queue_items.append({
                "index": index,
                "url": url,
                "key": key,
                "title": "",
                "state": state,
                "reason": "",
                "reason_code": reason_code,
                "duplicate_of": duplicate_of,
                "removed": False,
                "iid": f"queue_{index}",
            })

        with self.queue_lock:
            self.queue_items = queue_items

        with self.ui_state_lock:
            self.dirty_queue_indices.clear()
            self.queue_summary_dirty = False

        for item in queue_items:
            self.queue_tree.insert(
                "",
                "end",
                iid=item["iid"],
                values=(
                    item["index"] + 1,
                    self._queue_display_title(item),
                    self._queue_state_text(item["state"]),
                    self._queue_reason_text(item),
                ),
            )

        self._update_queue_summary()
        return active_indices

    def _queue_match_filter(self, info_dict, *, incomplete=False):
        queue_index = self.current_queue_index
        if queue_index is None:
            return None

        title = (
            info_dict.get("title")
            or info_dict.get("fulltitle")
            or info_dict.get("id")
        )

        if title:
            self._queue_update(
                queue_index,
                title=title,
                state="extracting" if incomplete else "downloading",
            )
            self._set_current_video_title(title)

        return None

    def _set_current_video_title(self, title):
        if not title:
            return

        self._set_current_video_text(
            self.tr("current_video", title=title)
        )

    def _friendly_error(self, exc):
        message = str(exc).strip()
        message = re.sub(r"^(?:ERROR:\s*)+", "", message, flags=re.IGNORECASE)
        message = re.sub(r"\s+", " ", message)
        if len(message) > 420:
            message = message[:417].rstrip() + "..."
        return message or exc.__class__.__name__

    def handle_ydl_message(self, message):
        queue_index = self.current_queue_index
        if queue_index is None:
            return

        lower = message.lower()

        if "has already been recorded in the archive" in lower:
            self.current_runtime_skip_state = "skip_duplicate"
            self.current_runtime_skip_reason = self.tr("duplicate_reason", index=queue_index + 1)
            self._queue_update(
                queue_index,
                state="skip_duplicate",
                reason=self.current_runtime_skip_reason,
            )
            return

        if "has already been downloaded" in lower:
            self.current_runtime_skip_state = "skip_existing"
            self.current_runtime_skip_reason = self.tr("existing_reason")
            self._queue_update(
                queue_index,
                state="skip_existing",
                reason_code="existing",
            )

    def _remove_selected_queue_items(self):
        if not hasattr(self, "queue_tree"):
            return

        selected = list(self.queue_tree.selection())
        if not selected:
            return

        removed_count = 0
        blocked_current = False
        changed_indices = []

        for iid in selected:
            match = re.fullmatch(r"queue_(\d+)", iid)
            if not match:
                continue

            queue_index = int(match.group(1))

            if queue_index == self.current_queue_index and self.is_downloading:
                blocked_current = True
                continue

            with self.queue_lock:
                if not (0 <= queue_index < len(self.queue_items)):
                    continue

                item = self.queue_items[queue_index]
                if item.get("removed"):
                    continue

                item["removed"] = True
                changed_indices.append(queue_index)
                removed_count += 1

        for queue_index in changed_indices:
            self._queue_render_row(queue_index)

        # Remaining rows may need new visible numbering.
        self._render_all_queue_rows()
        self._mark_queue_summary_dirty()

        if removed_count:
            self.log(
                self.tr(
                    "queue_removed_log",
                    count=removed_count,
                )
            )

        if blocked_current:
            messagebox.showwarning(
                self.tr("queue_remove_current_title"),
                self.tr("queue_remove_current"),
            )

    def _mark_remaining_not_run(self, active_indices, start_position, reason_code):
        for queue_index in active_indices[start_position:]:
            with self.queue_lock:
                if not (0 <= queue_index < len(self.queue_items)):
                    continue
                state = self.queue_items[queue_index].get("state")
            with self.queue_lock:
                removed = self.queue_items[queue_index].get("removed", False)
            if removed:
                continue

            if state in {"pending", "extracting"}:
                self._queue_update(
                    queue_index,
                    state="not_run",
                    reason_code=reason_code,
                )

    @staticmethod
    def _parse_urls(text):
        parts = re.split(r"[\s,]+", text.strip())
        result = []

        for item in parts:
            item = item.strip()
            if item:
                result.append(item)

        return result

    def _download_single(self):
        url = self.single_url.get().strip()
        if not url:
            messagebox.showwarning(self.tr("missing_link_title"), self.tr("missing_link_single"))
            return
        self._start_download([url])

    def _download_multiple(self):
        urls = self._parse_urls(self.multi_urls.get("1.0", "end"))
        if not urls:
            messagebox.showwarning(
                self.tr("missing_link_title"),
                self.tr("missing_link_multi"),
            )
            return
        self._start_download(urls)

    def _start_download(self, urls):
        if self.is_downloading:
            messagebox.showinfo(
                self.tr("downloading_title"),
                self.tr("already_downloading"),
            )
            return

        config = self._capture_ui_config()
        if not self._validate_ui_config(config):
            return

        self._save_settings()
        self._set_active_config(config)

        active_indices = self._prepare_queue(urls)
        self.notebook.select(self.queue_tab)

        self.is_downloading = True
        self.is_paused = False
        self.job_download_archive = set()
        self.job_completed_ids = set()
        self.aria2_disabled_for_job = False
        self.aria2_active = False
        self.aria2_received_data = False
        self.aria2_watchdog_token += 1
        self.suspended_child_pids.clear()
        self.download_gate.set()

        self._set_download_buttons(False)
        self._set_config_enabled(False)
        self._set_pause_enabled(True)
        self.pause_btn.configure(text=self.tr("pause"))

        self.progress_var.set(0)
        self.progress_text.configure(text="0%")

        threading.Thread(
            target=self._prefetch_then_download_worker,
            args=(active_indices,),
            daemon=True,
        ).start()

    @staticmethod
    def _normal_format_selector(quality, container):
        if quality == "Best":
            if container == "mp4":
                return (
                    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                    "bestvideo+bestaudio/best"
                )
            if container == "webm":
                return (
                    "bestvideo[ext=webm]+bestaudio[ext=webm]/"
                    "bestvideo+bestaudio/best"
                )
            return "bestvideo+bestaudio/best"

        q = int(quality)

        if container == "mp4":
            return (
                f"bestvideo[height<={q}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={q}]+bestaudio/"
                f"best[height<={q}]"
            )

        if container == "webm":
            return (
                f"bestvideo[height<={q}][ext=webm]+bestaudio[ext=webm]/"
                f"bestvideo[height<={q}]+bestaudio/"
                f"best[height<={q}]"
            )

        return (
            f"bestvideo[height<={q}]+bestaudio/"
            f"best[height<={q}]"
        )

    @staticmethod
    def _hls_format_selector(quality):
        """
        Prefer HLS video+audio streams. Some YouTube responses expose muxed HLS,
        while others may expose separate HLS video/audio streams.
        """
        if quality == "Best":
            return (
                "bestvideo[protocol^=m3u8]+bestaudio[protocol^=m3u8]/"
                "best[protocol^=m3u8]"
            )

        q = int(quality)
        return (
            f"bestvideo[protocol^=m3u8][height<={q}]"
            f"+bestaudio[protocol^=m3u8]/"
            f"best[protocol^=m3u8][height<={q}]/"
            "bestvideo[protocol^=m3u8]+bestaudio[protocol^=m3u8]/"
            "best[protocol^=m3u8]"
        )

    @staticmethod
    def _format_duration(seconds):
        if seconds is None:
            return "--"

        try:
            seconds = max(0, int(round(float(seconds))))
        except (TypeError, ValueError, OverflowError):
            return "--"

        hours, rem = divmod(seconds, 3600)
        minutes, secs = divmod(rem, 60)

        if hours:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"

    @staticmethod
    def _aria2_size_to_bytes(value, unit):
        multipliers = {
            "B": 1,
            "KiB": 1024,
            "MiB": 1024 ** 2,
            "GiB": 1024 ** 3,
            "TiB": 1024 ** 4,
        }
        try:
            return float(value) * multipliers[unit]
        except (KeyError, TypeError, ValueError):
            return None

    @staticmethod
    def _parse_aria2_eta(value):
        if not value or value == "--":
            return None

        total = 0
        matched = False
        for number, suffix in re.findall(r"(\d+)([dhms])", value):
            matched = True
            number = int(number)
            total += number * {
                "d": 86400,
                "h": 3600,
                "m": 60,
                "s": 1,
            }[suffix]

        return total if matched else None

    def _reset_speed_estimator(self):
        with self.speed_lock:
            self.speed_samples = []
            self.speed_transfer_key = None

    def _native_speed_and_eta(
        self,
        *,
        transfer_key,
        downloaded,
        total,
        reported_speed=None,
        reported_eta=None,
    ):
        """
        Calculate a stable rolling speed from actual downloaded-byte deltas.
        A 4-second window is less jumpy than per-hook instantaneous values.
        """
        now = time.monotonic()
        downloaded = float(downloaded or 0)

        with self.speed_lock:
            if (
                self.speed_transfer_key != transfer_key
                or (
                    self.speed_samples
                    and downloaded < self.speed_samples[-1][1]
                )
            ):
                self.speed_transfer_key = transfer_key
                self.speed_samples = [(now, downloaded)]
            else:
                self.speed_samples.append((now, downloaded))

            cutoff = now - self.speed_window_seconds

            # Keep one sample just before the cutoff so the measurement still
            # covers almost the whole rolling window.
            while (
                len(self.speed_samples) > 2
                and self.speed_samples[1][0] < cutoff
            ):
                self.speed_samples.pop(0)

            speed = None

            if len(self.speed_samples) >= 2:
                first_t, first_b = self.speed_samples[0]
                last_t, last_b = self.speed_samples[-1]
                elapsed = last_t - first_t

                if elapsed >= 0.6 and last_b >= first_b:
                    measured = (last_b - first_b) / elapsed
                    if measured > 0:
                        speed = measured

        # During the first fraction of a second, yt-dlp's own speed is a
        # better fallback than displaying 0.
        if not speed and reported_speed:
            try:
                if float(reported_speed) > 0:
                    speed = float(reported_speed)
            except (TypeError, ValueError):
                pass

        eta = None
        if speed and total and float(total) > downloaded:
            eta = (float(total) - downloaded) / speed
        elif reported_eta is not None:
            try:
                eta = max(0.0, float(reported_eta))
            except (TypeError, ValueError):
                pass

        return speed, eta

    def _update_progress_display(
        self,
        *,
        percent=None,
        speed=None,
        eta=None,
        eta_approx=False,
    ):
        parts = []

        if percent is not None:
            parts.append(
                f"{max(0.0, min(100.0, float(percent))):.1f}%"
            )

        if speed and speed > 0:
            parts.append(f"{self._human_bytes(speed)}/s")
        else:
            parts.append(self.tr("speed_calculating"))

        if eta is not None:
            eta_text = self._format_duration(eta)
            key = (
                "remaining_approx"
                if eta_approx
                else "remaining_exact"
            )
            parts.append(self.tr(key, eta=eta_text))
        else:
            parts.append(self.tr("eta_calculating"))

        self._set_progress_ui(
            percent=percent,
            text="  |  ".join(parts),
        )

    def _parse_aria2_progress_line(self, line):
        """
        Parse aria2's documented console readout, e.g.
        [#2089b0 400.0KiB/33.2MiB(1%) CN:1 DL:115.7KiB ETA:4m51s]
        """
        if "[#" not in line:
            return False

        percent = None
        speed = None
        eta = None

        pct_match = re.search(r"\((\d+(?:\.\d+)?)%\)", line)
        if pct_match:
            percent = float(pct_match.group(1))

        speed_match = re.search(
            r"\b(?:DL|SPD)\s*:\s*"
            r"([0-9.]+)\s*(B|KiB|MiB|GiB|TiB)"
            r"(?:/s|s)?",
            line,
            flags=re.IGNORECASE,
        )
        if speed_match:
            unit = speed_match.group(2)
            # Normalize capitalization after IGNORECASE.
            unit = {
                "b": "B",
                "kib": "KiB",
                "mib": "MiB",
                "gib": "GiB",
                "tib": "TiB",
            }.get(unit.lower(), unit)
            speed = self._aria2_size_to_bytes(
                speed_match.group(1),
                unit,
            )

        eta_match = re.search(
            r"\bETA\s*:\s*([0-9dhms]+|--)",
            line,
            flags=re.IGNORECASE,
        )
        if eta_match:
            eta = self._parse_aria2_eta(
                eta_match.group(1).lower()
            )

        size_match = re.search(
            r"\s([0-9.]+)(B|KiB|MiB|GiB|TiB)"
            r"/([0-9.]+)(B|KiB|MiB|GiB|TiB)"
            r"\(",
            line,
            flags=re.IGNORECASE,
        )

        if size_match:
            def normalized_unit(raw):
                return {
                    "b": "B",
                    "kib": "KiB",
                    "mib": "MiB",
                    "gib": "GiB",
                    "tib": "TiB",
                }.get(raw.lower(), raw)

            completed = self._aria2_size_to_bytes(
                size_match.group(1),
                normalized_unit(size_match.group(2)),
            )
            total = self._aria2_size_to_bytes(
                size_match.group(3),
                normalized_unit(size_match.group(4)),
            )

            if completed and completed > 0:
                self.aria2_received_data = True

            if (
                percent is None
                and completed is not None
                and total
            ):
                percent = completed * 100.0 / total

        if speed and speed > 0:
            self.aria2_received_data = True

        if percent is None and speed is None and eta is None:
            return False

        self._update_progress_display(
            percent=percent,
            speed=speed,
            eta=eta,
            eta_approx=False,
        )
        return True

    def _run_aria2_process_with_progress(self, cmd, info_dict):
        """
        Run aria2 directly so its official live console readout can drive
        the GUI's speed/ETA. yt-dlp's ExternalFD normally only calls the
        progress hook once, after an external downloader finishes.

        Start the watchdog only after extraction is complete and aria2 is
        actually about to launch.
        """
        cmd, requested, connections = tune_aria2_command(cmd, info_dict)
        if connections != requested:
            self.log(self.tr(
                "aria2_connections_adjusted",
                requested=requested,
                effective=connections,
            ))

        self._start_aria2_watchdog(connections)

        creationflags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if os.name == "nt"
            else 0
        )

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            bufsize=0,
            creationflags=creationflags,
        )

        output_fragments = []
        current = bytearray()

        try:
            while True:
                chunk = process.stdout.read(1) if process.stdout else b""

                if not chunk:
                    if process.poll() is not None:
                        break
                    time.sleep(0.01)
                    continue

                if chunk in (b"\\r", b"\\n"):
                    if current:
                        line = current.decode(
                            "utf-8",
                            errors="replace",
                        ).strip()
                        current.clear()

                        if line:
                            parsed = self._parse_aria2_progress_line(line)
                            if not parsed:
                                output_fragments.append(line)
                    continue

                current.extend(chunk)

            if current:
                line = current.decode(
                    "utf-8",
                    errors="replace",
                ).strip()
                if line:
                    parsed = self._parse_aria2_progress_line(line)
                    if not parsed:
                        output_fragments.append(line)

            returncode = process.wait()

        finally:
            self._stop_aria2_watchdog()
            if process.stdout:
                process.stdout.close()

        output = "\\n".join(output_fragments[-80:])
        return output, output, returncode

    def _progress_hook(self, data):
        # Cooperative pause: yt-dlp reaches this hook repeatedly while
        # downloading. The current network chunk/fragment may finish first.
        self._wait_if_paused()
        status = data.get("status")
        info_dict = data.get("info_dict") or {}

        title = (
            info_dict.get("title")
            or info_dict.get("fulltitle")
            or info_dict.get("id")
        )
        if title and self.current_queue_index is not None:
            self._queue_update(
                self.current_queue_index,
                title=title,
            )
            self._set_current_video_title(title)

        if status == "downloading":
            if self.current_queue_index is not None:
                self._queue_update(
                    self.current_queue_index,
                    state="downloading",
                )
            downloaded = data.get("downloaded_bytes") or 0

            exact_total = data.get("total_bytes")
            estimated_total = data.get("total_bytes_estimate")
            total = exact_total or estimated_total or 0
            total_is_approx = exact_total is None and bool(estimated_total)

            transfer_key = (
                data.get("filename")
                or f"{self.current_queue_index}:"
                   f"{info_dict.get('format_id', '')}:"
                   f"{info_dict.get('id', '')}"
            )

            speed, eta = self._native_speed_and_eta(
                transfer_key=transfer_key,
                downloaded=downloaded,
                total=total,
                reported_speed=data.get("speed"),
                reported_eta=data.get("eta"),
            )

            percent = None
            if total:
                percent = max(
                    0.0,
                    min(100.0, downloaded * 100.0 / total),
                )

            # aria2 has its own live process parser. The progress hook for an
            # external downloader normally fires only after completion, so do
            # not overwrite the live aria2 values while aria2 is active.
            if not self.aria2_active:
                self._update_progress_display(
                    percent=percent,
                    speed=speed,
                    eta=eta,
                    eta_approx=total_is_approx,
                )

        elif status == "finished":
            self._reset_speed_estimator()
            if self.current_queue_index is not None:
                self._queue_update(
                    self.current_queue_index,
                    state="processing",
                )
            self._set_progress_ui(
                percent=100,
                text=self.tr("processing"),
            )

    @staticmethod
    def _human_bytes(value):
        value = float(value)

        for unit in ["B", "KB", "MB", "GB"]:
            if value < 1024:
                return f"{value:.1f} {unit}"
            value /= 1024

        return f"{value:.1f} TB"

    def _postprocessors_for_container(self, container, force_convert=False):
        # Remux is lossless and fast. For WEBM HLS fallback, conversion may
        # be required because HLS commonly carries codecs not valid in WebM.
        if force_convert:
            return [{
                "key": "FFmpegVideoConvertor",
                "preferedformat": container,
            }]

        return [{
            "key": "FFmpegVideoRemuxer",
            "preferedformat": container,
        }]

    def _build_auth_options(self, auth_browser, cookie_file):
        if auth_browser == "none":
            return {}

        if auth_browser == "cookie_file":
            cookie_path = validate_cookie_file(cookie_file)
            return {"cookiefile": str(cookie_path)}

        profile = find_browser_cookie_profile(auth_browser)
        if profile is None:
            raise BrowserCookieError(
                self.tr(
                    "browser_cookie_missing",
                    browser=auth_browser.title(),
                )
            )

        self.log(
            self.tr(
                "browser_cookie_profile",
                profile=str(profile),
            )
        )
        return {
            "cookiesfrombrowser": (
                auth_browser,
                str(profile),
                None,
                None,
            )
        }

    def _post_download_hook(self, filename):
        # Called after a video file completes post-processing.
        # The hook is intentionally lightweight; completion accounting is
        # primarily based on yt-dlp return status.
        return None

    def _make_options(
        self,
        folder,
        quality,
        container,
        auth_browser,
        cookie_file,
        connections,
        *,
        hls_fallback=False,
        force_native=False,
    ):
        if hls_fallback:
            format_selector = self._hls_format_selector(quality)
        else:
            format_selector = self._normal_format_selector(
                quality,
                container,
            )

        options = {
            "format": format_selector,
            "merge_output_format": container,
            "final_ext": container,
            "outtmpl": str(
                Path(folder) / "%(title).180B.%(ext)s"
            ),
            "noplaylist": True,
            "continuedl": True,
            "overwrites": False,

            # More resilient networking for batch downloads.
            "retries": 10,
            "fragment_retries": 10,
            "extractor_retries": 5,
            "file_access_retries": 3,
            "sleep_interval_requests": 0.5,
            # DASH/HLS stay on yt-dlp's native downloader and use
            # concurrent fragments. Direct HTTP/HTTPS can use aria2c below.
            "concurrent_fragment_downloads": max(1, connections),

            # Shared in-memory archive for this job. This skips the same
            # extractor/video ID when it appears again in the current batch.
            "download_archive": self.job_download_archive,
            "match_filter": self._queue_match_filter,

            "progress_hooks": [self._progress_hook],
            "post_hooks": [self._post_download_hook],
            "logger": YTDLPLogger(self),

            "ffmpeg_location": str(self.ffmpeg_path.parent),
            "js_runtimes": {
                "deno": {
                    "path": str(self.deno_path),
                }
            },

            "postprocessors": self._postprocessors_for_container(
                container,
                force_convert=(hls_fallback and container == "webm"),
            ),
        }

        use_aria2 = (
            connections > 1
            and not hls_fallback
            and not force_native
            and not self.aria2_disabled_for_job
        )

        if use_aria2:
            # Hybrid strategy:
            # - direct HTTP/HTTPS -> aria2c multi-connection range download
            # - DASH/HLS manifests -> yt-dlp native concurrent fragments
            # New yt-dlp versions intentionally do not use aria2c for
            # DASH/HLS manifests.
            options["external_downloader"] = {
                "http": str(self.aria2c_path),
                "ftp": str(self.aria2c_path),
                "dash": "native",
                "m3u8": "native",
            }
            options["external_downloader_args"] = {
                "aria2c": [
                    "-x", str(connections),
                    "-s", str(connections),
                    "-k", "1M",
                    "--file-allocation=none",
                    "--summary-interval=1",
                    "--show-console-readout=true",
                    "--enable-color=false",
                    "--console-log-level=warn",
                    "--no-conf=true",
                    "--connect-timeout=8",
                    "--timeout=15",
                    "--max-tries=2",
                    "--retry-wait=1",
                ]
            }

        options.update(
            self._build_auth_options(auth_browser, cookie_file)
        )

        if hls_fallback:
            # web_safari HLS has become intermittent/locked down on YouTube.
            # Current yt-dlp guidance is to combine the default client with
            # web_safari rather than forcing web_safari by itself.
            options["extractor_args"] = {
                "youtube": {
                    "player_client": ["default", "web_safari"],
                }
            }

        return options

    def _find_aria2_processes(self):
        result = []
        try:
            current = psutil.Process(os.getpid())
            for child in current.children(recursive=True):
                try:
                    if child.name().lower() in {"aria2c.exe", "aria2c"}:
                        result.append(child)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        return result

    def _kill_aria2_processes(self):
        killed = False
        for proc in self._find_aria2_processes():
            try:
                proc.kill()
                killed = True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return killed

    def _start_aria2_watchdog(self, connections):
        """
        If aria2 starts but no download progress is observed within the first
        few seconds, terminate aria2. yt-dlp will then raise DownloadError and
        the normal aria2 -> native fallback path will take over.
        """
        self.aria2_active = True
        self.aria2_received_data = False
        self.aria2_watchdog_token += 1
        token = self.aria2_watchdog_token
        timeout = self.aria2_start_timeout_seconds

        self.set_status(
            self.tr(
                "aria2_connecting",
                connections=connections,
            )
        )
        self.log(
            self.tr(
                "aria2_connecting",
                connections=connections,
            )
        )

        def watchdog():
            # Check ten times per second so Pause/Resume remains responsive.
            for _ in range(timeout * 10):
                if token != self.aria2_watchdog_token:
                    return
                if not self.aria2_active or self.aria2_received_data:
                    return
                self._wait_if_paused()
                time.sleep(0.1)

            if token != self.aria2_watchdog_token:
                return

            if self.aria2_active and not self.aria2_received_data:
                self.log(
                    self.tr(
                        "aria2_start_timeout_log",
                        seconds=timeout,
                    )
                )
                self.set_status(
                    self.tr(
                        "aria2_start_timeout",
                        seconds=timeout,
                    )
                )
                self._kill_aria2_processes()

        threading.Thread(
            target=watchdog,
            daemon=True,
        ).start()

    def _stop_aria2_watchdog(self):
        self.aria2_active = False
        self.aria2_watchdog_token += 1

    @staticmethod
    def _aria2_exit_code(exc):
        message = str(exc)
        match = re.search(
            r"aria2c\s+exited\s+with\s+code\s+(\d+)",
            message,
            flags=re.IGNORECASE,
        )
        if match:
            return int(match.group(1))
        return None

    def _download_hls_fallback(
        self,
        url,
        folder,
        quality,
        container,
        auth_browser,
        cookie_file,
        connections,
    ):
        self.log(self.tr("403_retry"))
        self.set_status(self.tr("403_status"))
        self._set_progress_ui(
            percent=0,
            text=self.tr("retrying"),
        )

        self._wait_if_paused()

        # First fallback attempt: yt-dlp default + web_safari.
        fallback_options = self._make_options(
            folder,
            quality,
            container,
            auth_browser,
            cookie_file,
            connections,
            hls_fallback=True,
            force_native=True,
        )

        try:
            self._download_with_page_reload_retry(
                fallback_options,
                url,
            )

            self.log(self.tr("fallback_success"))
            return True

        except DownloadError as exc:
            if self._looks_like_antibot(exc):
                raise

            if self._looks_like_cookie_error(exc):
                raise

            retryable = (
                self._looks_like_format_unavailable(exc)
                or self._looks_like_403(exc)
            )

            if not retryable:
                raise

        # No repeated retries. Try once more with only the default client.
        self.log(self.tr("hls_default_retry"))

        default_options = self._make_options(
            folder,
            quality,
            container,
            auth_browser,
            cookie_file,
            connections,
            hls_fallback=True,
            force_native=True,
        )
        default_options["extractor_args"] = {
            "youtube": {
                "player_client": ["default"],
            }
        }

        try:
            self._download_with_page_reload_retry(
                default_options,
                url,
            )

            self.log(self.tr("fallback_success"))
            return True

        except DownloadError as exc:
            if self._looks_like_antibot(exc):
                raise

            if self._looks_like_cookie_error(exc):
                raise

            last_exc = exc

        if auth_browser == "none":
            message = self.tr("hls_unavailable_no_auth")
        else:
            message = self.tr("hls_unavailable_auth")

        self.log(message)
        raise DownloadError(message) from last_exc

    @staticmethod
    def _looks_like_format_unavailable(exc):
        message = str(exc).lower()
        return (
            "requested format is not available" in message
            or "only images are available for download" in message
            or "no video formats found" in message
        )

    @staticmethod
    def _looks_like_403(exc):
        text = str(exc).lower()
        return (
            "http error 403" in text
            or "403 forbidden" in text
            or "forbidden" in text
        )

    @staticmethod
    def _looks_like_page_reload(exc):
        return (
            "the page needs to be reloaded"
            in str(exc).lower()
        )

    def _download_with_page_reload_retry(self, options, url):
        """
        YouTube can occasionally return an UNPLAYABLE player response with
        'The page needs to be reloaded'.

        Retry exactly once after 2 seconds with a brand-new YoutubeDL instance.
        There is intentionally no retry loop.
        """
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                ydl.download([url])
            return True

        except DownloadError as exc:
            if not self._looks_like_page_reload(exc):
                raise

            self.log(self.tr("page_reload_retry"))
            self.set_status(self.tr("page_reload_status"))

            for _ in range(20):
                self._wait_if_paused()
                time.sleep(0.1)

            try:
                with yt_dlp.YoutubeDL(dict(options)) as ydl:
                    ydl.download([url])

                self.log(self.tr("page_reload_recovered"))
                return True

            except DownloadError as retry_exc:
                if self._looks_like_page_reload(retry_exc):
                    # Keep the original phrase in the raised error so the
                    # worker can identify this as a batch-level player failure.
                    raise DownloadError(
                        self.tr("page_reload_failed")
                    ) from retry_exc
                raise

    @staticmethod
    def _looks_like_antibot(exc):
        message = str(exc).lower()
        markers = (
            "sign in to confirm you're not a bot",
            "sign in to confirm you’re not a bot",
            "use --cookies-from-browser or --cookies",
            "confirm you are not a bot",
            "confirm you're not a bot",
            "confirm you’re not a bot",
        )
        return any(marker in message for marker in markers)

    @staticmethod
    def _looks_like_cookie_error(exc):
        message = str(exc).lower()
        markers = (
            "cookies database",
            "cookie database",
            "could not copy chrome cookie database",
            "failed to load cookies",
            "cookie file not found",
            "could not read cookie file",
            "netscape/mozilla cookie format",
        )
        return any(marker in message for marker in markers)

    def _download_url(
        self,
        url,
        folder,
        quality,
        container,
        auth_browser,
        cookie_file,
        connections,
    ):
        self._wait_if_paused()

        primary_options = self._make_options(
            folder,
            quality,
            container,
            auth_browser,
            cookie_file,
            connections,
            hls_fallback=False,
            force_native=False,
        )

        use_aria2_this_attempt = (
            connections > 1
            and not self.aria2_disabled_for_job
        )

        try:
            self._download_with_page_reload_retry(
                primary_options,
                url,
            )

            self._stop_aria2_watchdog()
            return True

        except DownloadError as exc:
            self._stop_aria2_watchdog()
            if self._looks_like_antibot(exc):
                raise

            if self._looks_like_cookie_error(exc):
                raise

            aria2_code = self._aria2_exit_code(exc)
            message_lower = str(exc).lower()

            # If the watchdog had to terminate aria2 before it returned its
            # own exit code, yt-dlp may report a generic external downloader
            # failure. Treat it exactly like an aria2 failure.
            watchdog_aria2_failure = (
                use_aria2_this_attempt
                and not self.aria2_received_data
                and (
                    "external downloader" in message_lower
                    or "aria2" in message_lower
                    or "exited with code" in message_lower
                )
            )

            if aria2_code is not None or watchdog_aria2_failure:
                # aria2 code 22 means a bad/unexpected HTTP response header.
                # YouTube/CDN responses can reject the multi-range path even
                # while yt-dlp's native downloader still succeeds.
                self.log(
                    self.tr(
                        "aria2_fallback",
                        code=aria2_code if aria2_code is not None else "timeout",
                    )
                )
                self.set_status(self.tr("aria2_status"))

                # Avoid retrying aria2 for every remaining item in a large
                # batch after the server has rejected this path once.
                self.aria2_disabled_for_job = True
                self.log(self.tr("aria2_disabled_job"))

                self._set_progress_ui(
                    percent=0,
                    text=self.tr("retrying"),
                )
                self._wait_if_paused()

                self._stop_aria2_watchdog()

                native_options = self._make_options(
                    folder,
                    quality,
                    container,
                    auth_browser,
                    cookie_file,
                    connections,
                    hls_fallback=False,
                    force_native=True,
                )

                try:
                    self._download_with_page_reload_retry(
                        native_options,
                        url,
                    )

                    self.log(self.tr("aria2_native_success"))
                    return True

                except DownloadError as native_exc:
                    if self._looks_like_antibot(native_exc):
                        raise

                    if self._looks_like_cookie_error(native_exc):
                        raise

                    if self._looks_like_403(native_exc):
                        return self._download_hls_fallback(
                            url,
                            folder,
                            quality,
                            container,
                            auth_browser,
                            cookie_file,
                            connections,
                        )

                    self.log(
                        self.tr(
                            "aria2_native_failed",
                            error=native_exc,
                        )
                    )
                    raise

            if self._looks_like_403(exc):
                return self._download_hls_fallback(
                    url,
                    folder,
                    quality,
                    container,
                    auth_browser,
                    cookie_file,
                    connections,
                )

            raise

    @staticmethod
    def _canonical_youtube_url(url):
        key = DownloaderApp._youtube_video_key(url)
        if key.startswith("youtube:"):
            video_id = key.split(":", 1)[1]
            return f"https://www.youtube.com/watch?v={video_id}"
        return url

    def _fetch_oembed_title(self, url):
        """
        Fetch only public embed metadata (title) from YouTube's oEmbed endpoint.

        This deliberately avoids yt-dlp extraction/player API calls during the
        initial queue-name pass, so title prefetch does not consume a second
        full YouTube extraction for every item before the real download starts.
        """
        canonical_url = self._canonical_youtube_url(url)
        endpoint = (
            "https://www.youtube.com/oembed?"
            + urlencode({
                "url": canonical_url,
                "format": "json",
            })
        )

        request = Request(
            endpoint,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/150.0 Safari/537.36"
                ),
                "Accept": "application/json",
            },
        )

        with urlopen(request, timeout=8) as response:
            raw = response.read()

        data = json.loads(raw.decode("utf-8", errors="replace"))
        title = str(data.get("title") or "").strip()

        if not title:
            raise ValueError("oEmbed response did not contain a title")

        return title

    @staticmethod
    def _existing_video_stems(folder):
        """
        Scan the output directory once and return existing filename stems.

        The comparison is case-insensitive (Windows behavior). Downloader temp
        files, thumbnails, subtitles and metadata sidecars are ignored.
        """
        folder_path = Path(folder)

        ignored_suffixes = {
            ".part",
            ".ytdl",
            ".aria2",
            ".tmp",
            ".temp",
            ".jpg",
            ".jpeg",
            ".png",
            ".webp",
            ".gif",
            ".vtt",
            ".srt",
            ".ass",
            ".lrc",
            ".json",
            ".description",
        }

        result = {}

        if not folder_path.exists():
            return result

        try:
            entries = list(folder_path.iterdir())
        except OSError:
            return result

        for entry in entries:
            try:
                if not entry.is_file():
                    continue
            except OSError:
                continue

            if entry.suffix.lower() in ignored_suffixes:
                continue

            result.setdefault(
                entry.stem.casefold(),
                entry.name,
            )

        return result

    def _mark_existing_titles_before_download(self, active_indices):
        """
        Required startup order:

        1. all available queue titles are resolved first;
        2. the selected output folder is scanned;
        3. rows whose final title already exists are marked Skip;
        4. only after the whole queue has been checked does downloading start.
        """
        config = self._get_active_config()
        folder = config["folder"]
        container = config["container"]

        existing_stems = self._existing_video_stems(folder)

        with self.queue_lock:
            candidate_indices = [
                idx
                for idx in active_indices
                if (
                    0 <= idx < len(self.queue_items)
                    and not self.queue_items[idx].get("removed")
                    and self.queue_items[idx].get("state")
                    not in {"skip_duplicate", "skip_existing"}
                )
            ]

        total = len(candidate_indices)

        outtmpl = str(
            Path(folder) / "%(title).180B.%(ext)s"
        )

        # Reuse one yt-dlp formatter for the whole scan instead of creating a
        # YoutubeDL instance for every title.
        with yt_dlp.YoutubeDL({
            "outtmpl": outtmpl,
            "quiet": True,
            "noprogress": True,
        }) as filename_ydl:
            for position, queue_index in enumerate(
                candidate_indices,
                start=1,
            ):
                self._wait_if_paused()

                with self.queue_lock:
                    if not (0 <= queue_index < len(self.queue_items)):
                        continue
                    item = dict(self.queue_items[queue_index])

                if item.get("removed"):
                    continue

                self.set_status(
                    self.tr(
                        "queue_check_existing",
                        index=position,
                        total=total,
                    )
                )

                title = str(item.get("title") or "").strip()

                # If oEmbed could not resolve the title, there is no reliable
                # filename to compare yet. The real yt-dlp download path will
                # still handle that video later.
                if not title:
                    continue

                try:
                    predicted_path = Path(
                        filename_ydl.prepare_filename({
                            "title": title,
                            "ext": container,
                        })
                    )
                except Exception as exc:
                    self.log(
                        "Existing-file name check failed: "
                        f"{title} | {self._friendly_error(exc)}"
                    )
                    continue

                existing_name = existing_stems.get(
                    predicted_path.stem.casefold()
                )

                if not existing_name:
                    continue

                self._queue_update(
                    queue_index,
                    state="skip_existing",
                    reason=self.tr(
                        "queue_existing_filename",
                        filename=existing_name,
                    ),
                    reason_code="existing",
                )

        with self.queue_lock:
            remaining = sum(
                1
                for idx in active_indices
                if (
                    0 <= idx < len(self.queue_items)
                    and not self.queue_items[idx].get("removed")
                    and self.queue_items[idx].get("state")
                    not in {"skip_duplicate", "skip_existing"}
                )
            )

        self.set_status(
            self.tr(
                "queue_check_existing_done",
                count=remaining,
            )
        )

        return remaining

    def _prefetch_then_download_worker(self, active_indices):
        """
        Resolve all unique queue titles before downloading, but do it through
        YouTube oEmbed instead of yt-dlp extraction.

        Up to 4 lightweight metadata requests run concurrently. There is no
        retry loop; failed titles are simply resolved later by the real yt-dlp
        download path.
        """
        with self.queue_lock:
            prefetch_indices = [
                idx
                for idx in active_indices
                if (
                    0 <= idx < len(self.queue_items)
                    and not self.queue_items[idx].get("removed")
                )
            ]

        total = len(prefetch_indices)

        if not total:
            self._mark_existing_titles_before_download(active_indices)
            self._download_worker(active_indices)
            return

        self.set_status(self.tr("queue_prefetch_source"))

        max_workers = min(4, total)
        completed_count = 0

        future_to_index = {}

        with ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="oembed-title",
        ) as executor:
            for queue_index in prefetch_indices:
                with self.queue_lock:
                    if not (0 <= queue_index < len(self.queue_items)):
                        continue
                    item = dict(self.queue_items[queue_index])

                if item.get("removed"):
                    continue

                self._queue_update(
                    queue_index,
                    state="extracting",
                    reason="",
                    reason_code="",
                )

                future = executor.submit(
                    self._fetch_oembed_title,
                    item["url"],
                )
                future_to_index[future] = queue_index

            for future in as_completed(future_to_index):
                self._wait_if_paused()

                queue_index = future_to_index[future]
                completed_count += 1

                with self.queue_lock:
                    if not (0 <= queue_index < len(self.queue_items)):
                        continue
                    item = dict(self.queue_items[queue_index])

                if item.get("removed"):
                    continue

                self.set_status(
                    self.tr(
                        "queue_prefetch",
                        index=completed_count,
                        total=len(future_to_index),
                    )
                )

                try:
                    title = future.result()

                    self._queue_update(
                        queue_index,
                        title=title,
                        state="pending",
                        reason="",
                        reason_code="",
                    )

                except Exception as exc:
                    # Do not expose a long extractor/anti-bot error in the
                    # Reason column. The real yt-dlp download may still work
                    # and will replace this with the actual download result.
                    self._queue_update(
                        queue_index,
                        state="pending",
                        reason=self.tr("queue_prefetch_failed"),
                        reason_code="",
                    )

                    self.log(
                        self.tr(
                            "queue_prefetch_log_error",
                            url=item["url"],
                            error=self._friendly_error(exc),
                        )
                    )

        self.set_status(self.tr("queue_prefetch_done"))

        # Do not start any video download until the entire title list has
        # finished its existing-file scan.
        self._mark_existing_titles_before_download(active_indices)

        self._download_worker(active_indices)


    def _download_worker(self, active_indices):
        successes = 0
        failures = 0

        with self.queue_lock:
            skipped = sum(
                1
                for item in self.queue_items
                if item.get("state")
                in {"skip_duplicate", "skip_existing"}
            )

        stopped_for_antibot = False
        stopped_for_cookie_error = False
        stopped_for_page_reload = False

        try:
            download_position = 0

            for raw_position, queue_index in enumerate(active_indices):
                self._wait_if_paused()

                with self.queue_lock:
                    if not (0 <= queue_index < len(self.queue_items)):
                        continue
                    item = dict(self.queue_items[queue_index])

                if item.get("removed"):
                    continue

                if item.get("state") in {
                    "skip_duplicate",
                    "skip_existing",
                }:
                    continue

                download_position += 1

                with self.queue_lock:
                    total_jobs = sum(
                        1
                        for idx in active_indices
                        if (
                            0 <= idx < len(self.queue_items)
                            and not self.queue_items[idx].get("removed")
                            and self.queue_items[idx].get("state")
                            not in {"skip_duplicate", "skip_existing"}
                        )
                    )

                position = download_position
                self.current_batch_total = total_jobs

                url = item["url"]
                self.current_queue_index = queue_index
                self.current_batch_position = position
                self.current_runtime_skip_state = None
                self.current_runtime_skip_reason = ""
                self._reset_speed_estimator()

                self._queue_update(
                    queue_index,
                    state="extracting",
                    reason="",
                    reason_code="",
                )

                with self.queue_lock:
                    prefetched_title = self.queue_items[queue_index].get("title")

                if prefetched_title:
                    self._set_current_video_text(
                        self.tr(
                            "current_video",
                            title=prefetched_title,
                        )
                    )
                else:
                    self._set_current_video_text(
                        self.tr("current_video_preparing")
                    )

                self._request_queue_focus(queue_index)

                config = self._get_active_config()
                folder = config["folder"]
                quality = config["quality"]
                container = config["container"]
                auth_browser = config["auth_browser"]
                cookie_file = config["cookie_file"]
                connections = int(config["connections"])

                quality_text = (
                    f"{quality}p"
                    if quality != "Best"
                    else self.tr("best")
                )
                self.current_quality_text = quality_text
                self.current_container_text = container.upper()

                if connections > 1:
                    self.log(
                        self.tr(
                            "parallel_log",
                            connections=connections,
                        )
                    )
                else:
                    self.log(self.tr("parallel_native"))

                if auth_browser not in {"none", "cookie_file"}:
                    self.log(
                        self.tr(
                            "cookie_browser_log",
                            browser=auth_browser.title(),
                        )
                    )

                self._set_progress_ui(
                    percent=0,
                    text="0%",
                )

                self.set_status(
                    self.tr(
                        "downloading_n",
                        index=position,
                        total=total_jobs,
                        quality=quality_text,
                        container=container.upper(),
                    )
                )

                self.log(f"\n=== [{position}/{total_jobs}] {url} ===")

                try:
                    archive_before = len(self.job_download_archive)

                    self._download_url(
                        url,
                        folder,
                        quality,
                        container,
                        auth_browser,
                        cookie_file,
                        connections,
                    )

                    archive_after = len(self.job_download_archive)

                    if self.current_runtime_skip_state:
                        skipped += 1
                        self._queue_update(
                            queue_index,
                            state=self.current_runtime_skip_state,
                            reason=self.current_runtime_skip_reason,
                            reason_code=(
                                "existing"
                                if self.current_runtime_skip_state == "skip_existing"
                                else ""
                            ),
                        )
                    elif archive_after == archive_before:
                        skipped += 1
                        self._queue_update(
                            queue_index,
                            state="skip_existing",
                            reason_code="existing",
                        )
                        with self.queue_lock:
                            title = self.queue_items[queue_index].get("title") or url
                        self.log(
                            self.tr(
                                "skip_duplicate",
                                title=title,
                            )
                        )
                    else:
                        successes += 1
                        self._queue_update(
                            queue_index,
                            state="done",
                            reason="",
                            reason_code="",
                        )
                        self.log(self.tr("done"))

                except Exception as exc:
                    failures += 1
                    friendly_error = self._friendly_error(exc)

                    self._queue_update(
                        queue_index,
                        state="error",
                        reason=friendly_error,
                        reason_code="",
                    )
                    self.log(self.tr("download_failed", error=exc))

                    if self._looks_like_page_reload(exc):
                        stopped_for_page_reload = True
                        self._mark_remaining_not_run(
                            active_indices,
                            raw_position + 1,
                            "stopped_reload",
                        )

                        self.log(self.tr("page_reload_log"))
                        self.set_status(self.tr("page_reload_title"))

                        self.after(
                            0,
                            messagebox.showwarning,
                            self.tr("page_reload_title"),
                            self.tr("page_reload_failed"),
                        )
                        break

                    if self._looks_like_cookie_error(exc) or isinstance(exc, BrowserCookieError):
                        stopped_for_cookie_error = True
                        self._mark_remaining_not_run(
                            active_indices,
                            position,
                            "stopped_cookie",
                        )

                        browser_label = (
                            self.tr("auth_cookie_file")
                            if auth_browser == "cookie_file"
                            else auth_browser.title()
                        )
                        self.set_status(self.tr("cookie_access_title"))
                        self.after(
                            0,
                            messagebox.showerror,
                            self.tr("cookie_access_title"),
                            self.tr(
                                "cookie_access_error",
                                browser=browser_label,
                                error=exc,
                            ),
                        )
                        break

                    if self._looks_like_antibot(exc):
                        stopped_for_antibot = True
                        self._mark_remaining_not_run(
                            active_indices,
                            position,
                            "stopped_antibot",
                        )

                        self.log(self.tr("anti_bot_log"))
                        self.set_status(
                            self.tr(
                                "batch_stopped_antibot",
                                success=successes,
                                failed=failures,
                            )
                        )

                        if auth_browser == "none":
                            popup_message = self.tr("anti_bot_no_auth")
                        else:
                            popup_message = self.tr(
                                "anti_bot_with_auth",
                                browser=auth_browser.title(),
                            )

                        self.after(
                            0,
                            messagebox.showwarning,
                            self.tr("anti_bot_title"),
                            popup_message,
                        )
                        break

                if (
                    position < total_jobs
                    and not stopped_for_antibot
                    and not stopped_for_cookie_error
                    and not stopped_for_page_reload
                ):
                    delay = random.randint(5, 10)
                    self.set_status(
                        self.tr("waiting_between", seconds=delay)
                    )

                    for _ in range(delay * 10):
                        self._wait_if_paused()
                        time.sleep(0.1)

            if skipped:
                self.log(self.tr("skipped", count=skipped))

            if (
                not stopped_for_antibot
                and not stopped_for_cookie_error
                and not stopped_for_page_reload
            ):
                self.set_status(
                    self.tr(
                        "batch_done",
                        success=successes,
                        failed=failures,
                        skipped=skipped,
                    )
                )

                if failures == 0:
                    self.after(
                        0,
                        messagebox.showinfo,
                        self.tr("complete_title"),
                        self.tr("complete_success", count=successes),
                    )
                else:
                    self.after(
                        0,
                        messagebox.showwarning,
                        self.tr("complete_title"),
                        self.tr(
                            "complete_partial",
                            success=successes,
                            failed=failures,
                            skipped=skipped,
                        ),
                    )

        finally:
            self._stop_aria2_watchdog()
            self._kill_aria2_processes()
            self._resume_download_children()

            self.current_queue_index = None
            self.current_batch_position = 0
            self.current_batch_total = 0
            self.current_quality_text = ""
            self.current_container_text = ""
            self.current_runtime_skip_state = None
            self.current_runtime_skip_reason = ""

            self.is_downloading = False
            self.is_paused = False
            self.download_gate.set()

            self._set_current_video_text(
                self.tr("current_video_none")
            )
            self.after(0, self._set_download_buttons, True)
            self.after(0, self._set_config_enabled, True)
            self.after(0, self._set_pause_enabled, False)
            self.after(
                0,
                self.pause_btn.configure,
                {"text": self.tr("pause")},
            )
            self.after(0, self._update_queue_summary)


if __name__ == "__main__":
    app = DownloaderApp()
    app.mainloop()
