"""
Audio Processing Worker & Telemetry Extractor for the Mobile / Web Backend.

Directly wraps `PrayerProcessor`, `PrayerMLEngine`, and `download_audio_from_url`
from `src/` so there is zero duplicated DSP/ML logic across platforms.
"""

import logging
import os
import shutil
import tempfile
import time

from config import DOWNLOADS_DIR, OUTPUT_FORMAT_PRESETS, QUALITY_PRESETS
from database import db as core_db
from downloader import download_audio_from_url, get_last_download_error
from errors import sanitize_public_error
from ml_engine import ml_engine
from processor import PrayerProcessor, _estimate_thresholds
from storage import upload_job_file
from store import app_store

logger = logging.getLogger(__name__)


def _build_real_analysis(processor_obj: PrayerProcessor, meta: dict, acoustic_ctx: dict, out_files: list) -> tuple:
    """
    Derive genuine acoustic purity score, waveform peaks, and per-Rakah breakdown
    directly from `PrayerProcessor` telemetry.
    """
    dur_sec = float(meta.get("duration_sec", 0.0) or 0.0)
    fatiha_ranges = meta.get("fatiha_ranges") or []
    surah_ranges = meta.get("surah_ranges") or []
    surahs = meta.get("surahs") or []
    rakahs_cnt = int(meta.get("rakahs_detected", 0) or 0)
    engine_used = str(meta.get("engine_used", "ml_acoustic") or "ml_acoustic")

    noise_floor_db = float(meta.get("noise_floor_db", -45.0))
    speech_p85_db = float(meta.get("speech_p85_db", -15.0))
    if acoustic_ctx and acoustic_ctx.get("frame_db"):
        noise_floor_db, _, speech_p85_db = _estimate_thresholds(acoustic_ctx["frame_db"])
    snr_db = max(6.0, min(42.0, speech_p85_db - noise_floor_db))

    if meta.get("remove_fatiha_applied") is not None:
        fatiha_removed = bool(meta.get("remove_fatiha_applied"))
    else:
        fatiha_removed = bool(
            processor_obj.remove_fatiha
            and engine_used not in ("ffmpeg_clean", "custom_trim")
            and meta.get("mode") != "rakahs"
        )

    if meta.get("kept_sec") is not None and float(meta.get("kept_sec") or 0.0) > 0:
        kept_sec = float(meta["kept_sec"])
    elif surah_ranges and fatiha_removed:
        kept_sec = sum(max(0, e - s) for s, e in surah_ranges) / 1000.0
    elif acoustic_ctx and acoustic_ctx.get("total_ms"):
        kept_sec = int(acoustic_ctx["total_ms"]) / 1000.0
    elif out_files:
        kept_sec = sum(float(f.get("duration_sec", 0.0) or 0.0) for f in out_files) or dur_sec
    else:
        kept_sec = dur_sec

    if dur_sec > 0:
        kept_sec = min(dur_sec, max(0.0, kept_sec))
    removed_sec = max(0.0, dur_sec - kept_sec)
    removed_pct = round((removed_sec / dur_sec) * 100.0, 1) if dur_sec > 0 else 0.0

    # Weighted purity score grounded in real SNR, denoising applied, and segmentation integrity
    snr_component = min(100.0, 68.0 + (snr_db - 8.0) * 1.15)
    seg_bonus = 4.0 if (rakahs_cnt > 0 or engine_used == "custom_trim") else 0.0
    purity_score = max(72, min(99, int(round(snr_component + seg_bonus))))

    # Pair Fatiha + Surah timelines cleanly per Rakah / custom clip
    segments = []
    full_count = max(len(surah_ranges), len(fatiha_ranges), rakahs_cnt)
    for idx in range(full_count):
        s_range = surah_ranges[idx] if idx < len(surah_ranges) else None
        f_range = fatiha_ranges[idx] if idx < len(fatiha_ranges) else None
        sname = surahs[idx] if idx < len(surahs) else ""
        if s_range or f_range:
            segments.append({
                "rakah": idx + 1,
                "surah": sname or (f"مقطع {idx + 1}" if engine_used == "custom_trim" else f"الركعة {idx + 1}"),
                "fatiha_start_sec": round(f_range[0] / 1000.0, 2) if f_range else None,
                "fatiha_end_sec": round(f_range[1] / 1000.0, 2) if f_range else None,
                "surah_start_sec": round(s_range[0] / 1000.0, 2) if s_range else None,
                "surah_end_sec": round(s_range[1] / 1000.0, 2) if s_range else None,
            })

    summary_notes = []
    if engine_used == "custom_trim":
        merge_note = "مدمجة في ملف واحد" if meta.get("custom_merged", True) else "مفصولة في ملفات مستقلة"
        summary_notes.append(f"تم القص حسب الطلب بدقة ({len(segments)} مقطع {merge_note}، إجمالي {kept_sec:.1f} ثانية)")
        clamped_cnt = int(meta.get("clamped_count", 0) or 0)
        dropped_cnt = int(meta.get("dropped_count", 0) or 0)
        if clamped_cnt > 0:
            summary_notes.append(f"تم ضبط {clamped_cnt} نطاق تلقائياً ليتوافق مع مدة التسجيل الفعلية")
        if dropped_cnt > 0:
            summary_notes.append(f"تم تخطي {dropped_cnt} نطاق غير صالح أو خارج مدة التسجيل")
    elif engine_used == "ffmpeg_clean":
        summary_notes.append("تمت تنقية الصوت وموازنة الشدة دون قص المقاطع")
    else:
        if fatiha_removed and fatiha_ranges:
            summary_notes.append(f"تم عزل وقص الفاتحة من {len(fatiha_ranges)} ركعة بدقة")
        elif meta.get("mode") == "rakahs" and rakahs_cnt > 0:
            summary_notes.append(f"تم الإبقاء على الفاتحة كاملة مع السورة في {rakahs_cnt} ركعة")
        if removed_sec >= 2.0:
            summary_notes.append(f"تمت إزالة {removed_sec:.1f} ثانية من التكبيرات والركوع والسجود ({removed_pct}%)")
    if snr_db >= 18.0:
        summary_notes.append("وضوح صوتي ممتاز وتباين قوي للتلاوة بعد التنقية")
    else:
        summary_notes.append("تم تطبيق فلترة الضوضاء وموازنة الصوت (Loudnorm)")

    peaks = meta.get("waveform_peaks") if isinstance(meta.get("waveform_peaks"), list) else []
    return purity_score, {
        "noise_floor_db": round(noise_floor_db, 1),
        "speech_level_db": round(speech_p85_db, 1),
        "snr_db": round(snr_db, 1),
        "original_sec": round(dur_sec, 2),
        "kept_sec": round(kept_sec, 2),
        "removed_sec": round(removed_sec, 2),
        "removed_pct": removed_pct,
        "ml_version": ml_engine.version,
        "engine_used": engine_used,
        "notes": summary_notes,
        "segments": segments,
        "waveform_peaks": [int(max(0, min(100, p))) for p in peaks[:96]],
        "output_count": len(out_files),
    }


def run_audio_job(job_id: str, input_path: str, title: str, mode: str,
                  source_type: str, source_url: str, user_settings: dict,
                  sensitivity: str = "normal", cleanup_input: bool = True,
                  trim_ranges: list = None, custom_merged: bool = True):
    """Execute a full download + DSP/ML segmentation + upload/store pipeline for an app job."""
    t_start = time.time()
    work_out_dir = tempfile.mkdtemp(prefix=f"naqaa_app_{job_id}_")
    local_audio = input_path

    try:
        job_now = app_store.get_job(job_id)
        if not job_now or job_now["status"] == "canceled":
            return

        if source_type == "url" and source_url:
            app_store.update_job_progress(job_id, 15, "preparing", "جاري تحميل الصوت من الرابط...")
            os.makedirs(DOWNLOADS_DIR, exist_ok=True)
            dl = download_audio_from_url(source_url, DOWNLOADS_DIR)
            if not dl or not dl.get("path"):
                dl_err = get_last_download_error().lower()
                if "sign in" in dl_err or "bot" in dl_err or "cookies" in dl_err:
                    raise RuntimeError(
                        "حظر يوتيوب التحميل التلقائي من الخادم السحابي. يمكنك تنزيل الصوت على جهازك ورفعه كملف مباشر، أو ضبط YOUTUBE_COOKIES في الخادم."
                    )
                raise RuntimeError("تعذر تنزيل الصوت من الرابط. تأكد من صحة الرابط أو ارفع الملف مباشرة من جهازك.")
            local_audio = dl["path"]
            if not title or title in ("تلاوة صلاة", "تلاوة من رابط"):
                title = dl.get("title") or title

        job_now = app_store.get_job(job_id)
        if not job_now or job_now["status"] == "canceled":
            return

        app_store.update_job_progress(job_id, 38, "analyzing", "جاري تحليل الخريطة الصوتية ونموذج التعلم الآلي...")

        cfg = app_store.get_all_config()
        # Apply per-job entitlements purely in memory — NEVER mutate shared global app_config!
        allow_ai = bool(cfg.get("allow_ai", True))
        ml_enabled = bool(cfg.get("ml_enabled", True))
        ml_blend_weight = float(cfg.get("ml_blend_weight", 0.45))
        effective_settings = dict(user_settings or {})
        raw_fmt = str(
            effective_settings.get("output_format") or cfg.get("default_output_format", "mp3")
        ).strip().lower()
        effective_settings["output_format"] = raw_fmt if raw_fmt in OUTPUT_FORMAT_PRESETS else "mp3"
        if cfg.get("monetization_enabled", False):
            job_owner = app_store.get_user(job_now["user_id"])
            if not job_owner or not job_owner.get("is_pro"):
                allow_ai = False
                if effective_settings.get("quality") == "high":
                    effective_settings["quality"] = "medium"
                if effective_settings.get("output_format") in ("flac", "wav"):
                    effective_settings["output_format"] = "mp3"

        proc = PrayerProcessor({
            **effective_settings,
            "sensitivity": sensitivity if sensitivity in ("normal", "missed_fatiha", "clipped_surah", "kept_takbeer") else "normal",
            "allow_ai": allow_ai,
            "ml_enabled": ml_enabled,
            "ml_blend_weight": ml_blend_weight,
            "enforce_telegram_limit": False,
        })

        if mode == "custom":
            app_store.update_job_progress(job_id, 62, "segmenting", "جاري قص المقاطع المحددة حسب الطلب...")
            out_paths = proc.process_custom_trim(
                local_audio,
                title,
                work_out_dir,
                ranges=trim_ranges or [],
                merged=bool(custom_merged),
                denoise=True,
                normalize_loudness=True,
            )
        elif mode == "merged":
            app_store.update_job_progress(job_id, 62, "segmenting", "جاري عزل الركعات وقص التكبيرات والركوع والسجود...")
            out_paths = proc.process_recitation_only(local_audio, title, work_out_dir, merged=True)
        elif mode == "separate":
            app_store.update_job_progress(job_id, 62, "segmenting", "جاري عزل الركعات وقص التكبيرات والركوع والسجود...")
            out_paths = proc.process_recitation_only(local_audio, title, work_out_dir, merged=False)
        elif mode == "rakahs":
            app_store.update_job_progress(job_id, 62, "segmenting", "جاري عزل الركعات وقص التكبيرات والركوع والسجود...")
            out_paths = proc.process_split_rakahs(local_audio, title, work_out_dir)
        elif mode == "clean":
            app_store.update_job_progress(job_id, 62, "segmenting", "جاري تنقية الصوت وموازنة الشدة...")
            out_paths = proc.process_clean(local_audio, title, work_out_dir)
        else:
            app_store.update_job_progress(job_id, 62, "segmenting", "جاري عزل الركعات وقص التكبيرات والركوع والسجود...")
            out_paths = proc.process_recitation_only(local_audio, title, work_out_dir, merged=True)

        if not out_paths:
            raise RuntimeError("لم ينتج أي ملف صوتي صالح من هذا التسجيل.")

        job_now = app_store.get_job(job_id)
        if not job_now or job_now["status"] == "canceled":
            return

        app_store.update_job_progress(job_id, 86, "exporting", "جاري رفع وحفظ النتائج النهائية...")

        uploaded_files = []
        for fpath in out_paths:
            fname = os.path.basename(fpath)
            dur_s = round(proc._get_duration_ms(fpath) / 1000.0, 2)
            meta_file = upload_job_file(job_id, fpath, fname)
            meta_file["duration_sec"] = dur_s
            uploaded_files.append(meta_file)

        meta = proc.last_run_meta or {}
        purity_score, analysis = _build_real_analysis(proc, meta, {}, uploaded_files)

        proc_ms = int((time.time() - t_start) * 1000)
        logger.info(
            "App job %s completed in %dms (mode=%s, engine=%s, rakahs=%d, outputs=%d)",
            job_id,
            proc_ms,
            mode,
            meta.get("engine_used", "ml_acoustic"),
            int(meta.get("rakahs_detected", 0) or 0),
            len(uploaded_files),
        )
        app_store.complete_job(
            job_id=job_id,
            duration_sec=float(meta.get("duration_sec", 0.0) or 0.0),
            rakahs_detected=int(meta.get("rakahs_detected", 0) or 0),
            surahs=meta.get("surahs", []),
            purity_score=purity_score,
            analysis=analysis,
            output_files=uploaded_files,
            features_snapshot=meta.get("features_snapshot", {}),
            engine_used=meta.get("engine_used", "ml_acoustic"),
            processing_ms=proc_ms,
        )

        # AI teacher distillation if Groq assisted
        if meta.get("engine_used") == "hybrid_ai" and meta.get("features_snapshot"):
            ml_engine.record_teacher_from_job(
                job_id,
                meta["features_snapshot"],
                meta.get("fatiha_ranges", []),
                meta.get("surah_ranges", []),
            )
            sync_ml_to_store()
            if app_store.get_all_config().get("ephemeral_mode", True):
                app_store.clear_job_features(job_id)

        # In strict non-hybrid ephemeral runs, raw input/work dirs are purged right below in `finally`

    except Exception as e:
        logger.error(f"App job {job_id} failed: {e}", exc_info=True)
        app_store.fail_job(
            job_id,
            sanitize_public_error(e, "تعذرت معالجة هذا التسجيل الصوتي؛ تأكد من سلامة الملف أو جرّب صيغة أخرى."),
        )
    finally:
        shutil.rmtree(work_out_dir, ignore_errors=True)
        if cleanup_input and local_audio and os.path.exists(local_audio):
            try:
                os.remove(local_audio)
            except OSError:
                pass


def record_app_feedback(job_id: str, feedback: str) -> int:
    """Convert mobile user feedback into ML experiences without duplicating jobs in core SQLite."""
    job = app_store.get_job(job_id, include_features=True)
    if not job:
        return 0
    app_store.set_job_feedback(job_id, feedback)
    snapshot = job.get("features") or {}
    if not snapshot:
        return 0

    items = []
    rakahs_det = int(job.get("rakahs_detected", 0) or 0)
    if feedback == "good":
        islands_snap = snapshot.get("islands", [])
        bnds_snap = snapshot.get("boundaries", [])
        has_pos_trans = any(bool(x.get("predicted_transition")) for x in islands_snap)
        has_pos_bnd = any(bool(b.get("chosen")) for b in bnds_snap)
        skip_all_zero_multi = (rakahs_det >= 2 and not has_pos_bnd)
        for item in islands_snap:
            if skip_all_zero_multi and not has_pos_trans:
                continue
            items.append(("transition", 1 if item.get("predicted_transition") else 0, item["features"], "mobile_feedback", 1.8, job_id))
        for cand in snapshot.get("fatiha_gaps", []):
            items.append(("fatiha_split", 1 if cand.get("chosen") else 0, cand["features"], "mobile_feedback", 1.8, job_id))
        for bnd in bnds_snap:
            if skip_all_zero_multi:
                continue
            items.append(("rakah_boundary", 1 if bnd.get("chosen") else 0, bnd["features"], "mobile_feedback", 1.8, job_id))
    elif feedback == "missed_fatiha":
        for cand in snapshot.get("fatiha_gaps", []):
            if cand.get("chosen"):
                items.append(("fatiha_split", 0, cand["features"], "mobile_feedback", 2.2, job_id))
            elif cand.get("t_rel", 0) >= 14000 and cand.get("gap_dur", 0) >= 450:
                items.append(("fatiha_split", 1, cand["features"], "mobile_feedback", 2.0, job_id))
    elif feedback == "clipped_surah":
        for item in snapshot.get("islands", []):
            if item.get("predicted_transition") and item.get("dur_ms", 0) >= 900:
                items.append(("transition", 0, item["features"], "mobile_feedback", 2.2, job_id))
        for cand in snapshot.get("fatiha_gaps", []):
            if cand.get("chosen"):
                items.append(("fatiha_split", 0, cand["features"], "mobile_feedback", 2.0, job_id))
    elif feedback == "kept_takbeer":
        for item in snapshot.get("islands", []):
            if not item.get("predicted_transition") and item.get("dur_ms", 0) <= 4500:
                items.append(("transition", 1, item["features"], "mobile_feedback", 2.2, job_id))

    if items:
        core_db.add_ml_experiences(items)
        ml_engine._maybe_auto_retrain(len(items))
        sync_ml_to_store()
    if app_store.get_all_config().get("ephemeral_mode", True):
        # Data has been distilled into ML experiences/weights; purge heavy raw job snapshot immediately
        app_store.clear_job_features(job_id)
    return len(items)


def _ml_keep_limit() -> int:
    try:
        cfg = app_store.get_all_config()
        return max(30, min(500, int(cfg.get("ml_experience_max_rows", 150) or 150)))
    except Exception:
        return 150


def count_local_tmp_debris(active_output_job_ids: set = None) -> int:
    """Count leftover temporary processing directories/files under OS temp, DOWNLOADS_DIR, and orphan output/app_jobs."""
    cnt = 0
    tmp_root = tempfile.gettempdir()
    prefixes = ("naqaa_app_", "naqaa_proc_", "naqaa_chunk_", "naqaa_yt_", "naqaa_url_")
    try:
        for name in os.listdir(tmp_root):
            if name.startswith(prefixes):
                cnt += 1
    except OSError:
        pass
    try:
        if os.path.isdir(DOWNLOADS_DIR):
            for name in os.listdir(DOWNLOADS_DIR):
                if not name.startswith("."):
                    cnt += 1
    except OSError:
        pass
    if active_output_job_ids is not None:
        from storage import APP_JOBS_DIR
        try:
            if os.path.isdir(APP_JOBS_DIR):
                for name in os.listdir(APP_JOBS_DIR):
                    if name not in active_output_job_ids and os.path.isdir(os.path.join(APP_JOBS_DIR, name)):
                        cnt += 1
        except OSError:
            pass
    return cnt


def sweep_local_tmp_debris(max_age_sec: int = 1800, active_output_job_ids: set = None) -> int:
    """Remove abandoned local temporary audio/chunk/youtube/processor dirs and orphaned app_jobs dirs."""
    removed = 0
    cutoff = time.time() - max(0, int(max_age_sec))
    tmp_root = tempfile.gettempdir()
    prefixes = ("naqaa_app_", "naqaa_proc_", "naqaa_chunk_", "naqaa_yt_", "naqaa_url_")
    try:
        for name in os.listdir(tmp_root):
            if not name.startswith(prefixes):
                continue
            full = os.path.join(tmp_root, name)
            try:
                if os.path.getmtime(full) < cutoff:
                    if os.path.isdir(full):
                        shutil.rmtree(full, ignore_errors=True)
                    else:
                        os.remove(full)
                    removed += 1
            except OSError:
                pass
    except OSError:
        pass

    try:
        if os.path.isdir(DOWNLOADS_DIR):
            for name in os.listdir(DOWNLOADS_DIR):
                full = os.path.join(DOWNLOADS_DIR, name)
                try:
                    if os.path.getmtime(full) < cutoff:
                        if os.path.isdir(full):
                            shutil.rmtree(full, ignore_errors=True)
                        else:
                            os.remove(full)
                        removed += 1
                except OSError:
                    pass
    except OSError:
        pass

    if active_output_job_ids is not None:
        from storage import APP_JOBS_DIR
        try:
            if os.path.isdir(APP_JOBS_DIR):
                for name in os.listdir(APP_JOBS_DIR):
                    if name in active_output_job_ids:
                        continue
                    full = os.path.join(APP_JOBS_DIR, name)
                    if os.path.isdir(full):
                        try:
                            if os.path.getmtime(full) < cutoff:
                                shutil.rmtree(full, ignore_errors=True)
                                removed += 1
                        except OSError:
                            pass
        except OSError:
            pass
    return removed


def sync_ml_to_store():
    """Prune old trained experiences and persist compact weights + rolling buffer in Postgres (`system_kv`)."""
    keep_limit = _ml_keep_limit()
    try:
        core_db.prune_ml_experiences(keep_latest=keep_limit)
        if app_store.get_all_config().get("ephemeral_mode", True):
            app_store.clear_stale_trained_features(max_age_hours=24)
    except Exception:
        pass
    if not app_store.is_postgres:
        return
    try:
        weights_path = ml_engine.weights_path
        if os.path.exists(weights_path):
            import json
            with open(weights_path, "r", encoding="utf-8") as fh:
                app_store.set_system_kv("ml_weights_snapshot", json.load(fh))
        exps = core_db.get_ml_experiences(limit=keep_limit)
        if exps:
            app_store.set_system_kv(
                "ml_experiences_snapshot",
                [
                    {
                        "task": e["task"],
                        "label": int(e["label"]),
                        "features": e["features"],
                        "source": e.get("source", "user_feedback"),
                        "weight": float(e.get("weight", 1.0)),
                        "job_id": e.get("job_id", ""),
                    }
                    for e in reversed(exps)
                ],
            )
        else:
            app_store.delete_system_kv("ml_experiences_snapshot")
    except Exception as e:
        logger.debug(f"Could not snapshot ML weights to store: {e}")


def restore_ml_from_store():
    """Restore persisted Postgres ML weights and experiences on container startup if present."""
    if not app_store.is_postgres:
        return
    try:
        if not core_db.get_ml_experiences(limit=1):
            exp_snap = app_store.get_system_kv("ml_experiences_snapshot")
            if isinstance(exp_snap, list) and exp_snap:
                items = [
                    (
                        item["task"],
                        int(item["label"]),
                        item["features"],
                        item.get("source", "user_feedback"),
                        float(item.get("weight", 1.0)),
                        item.get("job_id", ""),
                    )
                    for item in exp_snap
                    if isinstance(item, dict) and item.get("task") and item.get("features")
                ]
                if items:
                    core_db.add_ml_experiences(items)
        snap = app_store.get_system_kv("ml_weights_snapshot")
        if isinstance(snap, dict) and snap.get("models"):
            import json
            os.makedirs(os.path.dirname(os.path.abspath(ml_engine.weights_path)), exist_ok=True)
            with open(ml_engine.weights_path, "w", encoding="utf-8") as fh:
                json.dump(snap, fh, ensure_ascii=False)
            ml_engine._load_or_bootstrap()
    except Exception as e:
        logger.debug(f"Could not restore ML weights from store: {e}")
