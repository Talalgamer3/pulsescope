"""Stage 3D: Multilingual-Safe Cohort Clarity, 0-3.5s Hook FSM, Open-Loop & Payoff Engine."""

from __future__ import annotations

import re
from collections import Counter

from pulsescope.phase2.asr_offline import detect_text_language_hint
from pulsescope.schemas.common import ClearanceStatus, DiagnosticEvent
from pulsescope.schemas.phase1_models import (
    InputMeta,
    Layer1Report,
    Layer2Report,
    OCRFrameObservation,
)
from pulsescope.schemas.phase2_models import (
    ASRReport,
    NarrativeReport,
    OpenLoopSpan,
    ProsodyReport,
)
from pulsescope.utils.timecode import seconds_to_capcut_tc

# Unicode word extraction: keeps English, French accents (é, è, à, ç), Arabic, Spanish, etc.
_RE_WORD = re.compile(r"[^\W_]+", re.UNICODE)

_ENGLISH_STOPWORDS = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "if", "then", "else", "when", "while",
        "of", "in", "on", "at", "to", "for", "from", "by", "with", "about", "into",
        "through", "during", "before", "after", "above", "below", "up", "down", "out",
        "off", "over", "under", "again", "further", "once", "here", "there", "where",
        "why", "how", "all", "any", "both", "each", "few", "more", "most", "other",
        "some", "such", "no", "nor", "not", "only", "own", "same", "so", "than", "too",
        "very", "s", "t", "can", "will", "just", "don", "don't", "should", "now",
        "i", "me", "my", "myself", "we", "our", "ours", "you", "your", "yours",
        "he", "him", "his", "she", "her", "hers", "it", "its", "they", "them", "their",
        "what", "which", "who", "whom", "this", "that", "these", "those", "am", "is",
        "are", "was", "were", "be", "been", "being", "have", "has", "had", "having",
        "do", "does", "did", "doing", "would", "could", "might", "must", "shall",
        "i'm", "you're", "it's", "that's", "there's", "here's", "we're", "they're",
        "won't", "can't", "didn't", "doesn't", "isn't", "aren't", "wasn't", "weren't",
        "get", "got", "getting", "make", "made", "making", "go", "going", "gone", "went",
        "come", "came", "coming", "take", "took", "see", "saw", "seen", "know", "knew",
        "think", "thought", "say", "said", "saying", "tell", "told", "let", "put",
        "use", "using", "used",
    }
)

_MULTILINGUAL_STOPWORDS = frozenset(
    {
        # French common function words
        "le", "la", "les", "un", "une", "des", "du", "de", "d", "l", "et", "ou", "mais",
        "donc", "car", "ni", "que", "qui", "quoi", "dans", "sur", "sous", "avec", "sans",
        "pour", "par", "chez", "vers", "est", "sont", "suis", "êtes", "sommes", "être",
        "avoir", "fait", "faire", "pas", "plus", "très", "tout", "tous", "toute", "cette",
        "ces", "cet", "mon", "ton", "son", "mes", "tes", "ses", "notre", "votre", "leur",
        "vous", "nous", "ils", "elles", "elle", "lui", "moi", "toi", "ici", "voici", "voilà",
        # Arabic common particles
        "في", "من", "على", "إلى", "عن", "مع", "هذا", "هذه", "ذلك", "تلك", "التي", "الذي",
        "هو", "هي", "هم", "نحن", "أنا", "أنت", "كان", "كانت", "ما", "لا", "لم", "لن", "أن",
        "إن", "كل", "بعد", "قبل", "عند", "بين", "حتى", "أو", "ثم", "قد", "جدا", "بس", "يعني",
        # Spanish common function words
        "el", "los", "las", "una", "unos", "unas", "del", "por", "para", "con", "sin",
        "como", "pero", "más", "muy", "este", "esta", "esto", "eso", "que", "qué", "quien",
    }
)

_VAGUE_CLICKBAIT_STOPLIST = frozenset(
    {
        "wait", "watch", "end", "till", "until", "crazy", "insane", "wild", "unbelievable",
        "mindblowing", "shocking", "guys", "bro", "bruh", "dude", "fam", "bestie", "yall",
        "everyone", "everybody", "somebody", "nobody", "someone", "anyone", "people",
        "literally", "actually", "honestly", "basically", "seriously", "totally", "really",
        "super", "mega", "ultra", "definitely", "probably", "maybe",
        "ready", "part", "pov", "storytime", "thing", "things", "stuff", "something",
        "anything", "nothing", "everything", "way", "ways", "time", "times", "day", "today",
        "yesterday", "tomorrow", "video", "clip", "reel", "short", "tiktok", "post",
        "hey", "hello", "hi", "welcome", "back", "channel", "page", "account", "follow",
        "like", "comment", "share", "subscribe", "link", "bio", "check", "look", "listen",
        "hear", "believe", "imagine", "guess", "happen", "happens", "happened", "happening",
        "right", "wrong", "good", "bad", "best", "worst", "big", "small", "huge", "real",
        "true", "fake", "new", "old", "first", "last", "next", "final", "whole", "entire",
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "oh", "wow", "omg", "wtf", "lol", "haha",
        "um", "uh", "hmm", "yeah", "yep", "nope", "okay", "ok", "alright", "fine", "cool",
        "awesome", "amazing", "epic", "sick", "fire", "lit", "vibe", "vibes", "mood",
        "want", "wanted", "need", "needed", "try", "trying", "tried", "start", "started",
        "stop", "keep", "kept", "give", "gave", "show", "showed", "talk", "talking",
        "gonna", "wanna", "gotta", "kinda", "sorta", "lot", "lots", "much", "many",
        "ever", "never", "always", "sometimes", "still", "already", "yet", "soon",
        "pretty", "quite", "almost", "enough", "around", "away", "feel", "feels",
        "felt", "looks", "looked", "seem", "seems", "life", "world", "moment",
        "waitforit", "watchthis", "foryou", "fyp", "viral", "trending", "please", "thanks",
    }
)

_HOOK_PATTERNS: tuple[tuple[str, re.Pattern[str], float], ...] = (
    (
        "CURIOSITY_WHY_HOW",
        re.compile(r"\b(why|how|what happens when|the real reason|here'?s why|the truth about|how to)\b"),
        18.0,
    ),
    (
        "NUMBERED_LIST_PROMISE",
        re.compile(
            r"\b([1-9]|10|one|single|three|five)\s+(?:[a-z0-9'-]+\s+){0,2}"
            r"(mistakes?|secrets?|steps?|ways?|settings?|rules?|reasons?|tricks?|signs?|habits?|fixes?|hacks?)\b"
        ),
        22.0,
    ),
    (
        "CONTRARIAN_STOP_NEVER",
        re.compile(r"\b(stop\s+[a-z]+ing|never\s+[a-z]+|don'?t\s+ever|nobody\s+tells?\s+you|you'?re\s+doing\s+\w+\s+wrong|biggest\s+mistake)\b"),
        22.0,
    ),
    (
        "EXPERIMENT_STAKES",
        re.compile(r"\b(i\s+(tried|tested|spent|analyzed|quit|switched|built|lost|made)|after\s+\d+)\b"),
        18.0,
    ),
    (
        "CATAPHORIC_OPEN_LOOP",
        re.compile(r"\b(this\s+(one|single|tiny|hidden|simple)|before\s+you\s+(post|upload|export|buy|spend)|if\s+your\s+\w+)\b"),
        18.0,
    ),
)

_RE_THROAT_CLEARING = re.compile(
    r"\b(hey\s+guys|what'?s\s+up\s+guys|welcome\s+back|hello\s+everyone|hi\s+everyone|"
    r"so\s+today\s+i|in\s+today'?s\s+video|happy\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"good\s+(morning|afternoon|evening)|i\s+just\s+wanted\s+to\s+(talk|say|share)|"
    r"\b(um+|uh+)\b)"
)

_RE_STAKES_SPECIFICITY = re.compile(
    r"(\b\d+(?:\.\d+)?\s*(?:%|k|m|x|fps|lufs|db|hz|px|p|seconds?|minutes?|hours?|days?|views?|dollars?)?\b|"
    r"\$\d+|\b(double|triple|half|zero|ruin(?:s|ed|ing)?|kill(?:s|ed|ing)?|destroy(?:s|ed|ing)?|"
    r"save(?:s|d)?|cost(?:s)?|trap|penalty|blurry|washed|shadowban|200\s*views?)\b)"
)

_RE_PIVOT_ESCALATION = re.compile(
    r"\b(but|however|instead|actually|except|turns\s+out|here'?s\s+the\s+catch|"
    r"step\s*[2-9]|number\s*[2-9]|second|third|fourth|next\s+mistake|even\s+worse|"
    r"that'?s\s+not\s+all|the\s+problem\s+is|until|because|here'?s\s+how|fix\s+it)\b"
)

_RE_CLOSURE_CTA = re.compile(
    r"\b(follow\s+(me\s+)?for\s+more|like\s+and\s+(subscribe|follow)|thanks\s+for\s+watching|"
    r"thank\s+you\s+for\s+watching|comment\s+below|link\s+in\s+(my\s+)?bio|"
    r"hope\s+this\s+helped|see\s+you\s+in\s+the\s+next|that'?s\s+it\s+for\s+today|"
    r"don'?t\s+forget\s+to\s+(like|follow|subscribe))\b"
)

_RE_SAVE_UTILITY = re.compile(
    r"\b(step\s*[1-9]|settings?|preset|checklist|formula|framework|template|recipe|"
    r"1080p|30\s*fps|60\s*fps|rec\.?\s*709|lufs|bitrate|export|shortcut|ctrl\+|"
    r"first\b.*\bsecond|number\s+one|number\s+two|save\s+this)\b"
)

_RE_SHARE_IDENTITY = re.compile(
    r"\b(send\s+this|share\s+this|tag\s+a|your\s+friend|every\s+editor|every\s+creator|"
    r"unpopular\s+opinion|stop\s+doing|nobody\s+tells|truth\s+about|why\s+your)\b"
)


def _extract_domain_tokens(text: str) -> list[str]:
    """Return concrete, Unicode-safe domain tokens after removing stopwords and clickbait fluff."""
    raw = _RE_WORD.findall(text.lower())
    out: list[str] = []
    for tok in raw:
        clean = tok.strip("'")
        if len(clean) < 3:
            continue
        if clean.isdigit():
            continue
        if (
            clean in _ENGLISH_STOPWORDS
            or clean in _MULTILINGUAL_STOPWORDS
            or clean in _VAGUE_CLICKBAIT_STOPLIST
        ):
            continue
        out.append(clean)
    return out


def _window_text(
    asr: ASRReport,
    ocr_timeline: list[OCRFrameObservation],
    t_start: float,
    t_end: float,
) -> tuple[str, str]:
    """Return `(asr_text, ocr_text)` inside `[t_start, t_end]`."""
    asr_str = " ".join(
        w.word for w in asr.words if w.end_sec >= t_start and w.start_sec <= t_end
    )
    seen_ocr: list[str] = []
    for obs in ocr_timeline:
        if obs.text == "[VISUAL_TEXT]":
            continue
        if t_start <= obs.time_sec <= t_end and (not seen_ocr or seen_ocr[-1] != obs.text):
            seen_ocr.append(obs.text)
    return asr_str.strip(), " ".join(seen_ocr).strip()


def analyze_narrative_and_cohort(
    meta: InputMeta,
    layer1: Layer1Report,
    layer2: Layer2Report,
    asr: ASRReport,
    prosody: ProsodyReport,
) -> tuple[NarrativeReport, list[DiagnosticEvent]]:
    """Evaluate 0-5s topic clarity, 0-3.5s hook strength, pacing pivots, and payoff timing."""
    diagnostics: list[DiagnosticEvent] = []
    ocr_tl = layer1.ocr_timeline

    full_asr = asr.transcript_text.lower()
    full_ocr = " ".join(o.text.lower() for o in ocr_tl if o.text != "[VISUAL_TEXT]")
    full_text = f"{full_asr} {full_ocr}".strip()

    lang = asr.detected_language if asr.detected_language not in ("", "none") else detect_text_language_hint(full_text)
    if detect_text_language_hint(full_text) != "en":
        lang = detect_text_language_hint(full_text)
    is_english_speech = asr.is_speech_driven and lang == "en"
    is_non_english = lang not in ("en", "none")

    # ------------------------------------------------------------------
    # 1. 0–5s Opening Topic Clarity Audit (Unicode-safe)
    # ------------------------------------------------------------------
    asr_0_3, ocr_0_3 = _window_text(asr, ocr_tl, 0.0, 3.0)
    asr_0_5, ocr_0_5 = _window_text(asr, ocr_tl, 0.0, 5.0)
    toks_0_3 = _extract_domain_tokens(f"{asr_0_3} {ocr_0_3}")
    toks_0_5 = _extract_domain_tokens(f"{asr_0_5} {ocr_0_5}")

    counts_0_5 = Counter(toks_0_5)
    distinct_0_5 = list(counts_0_5.keys())
    inferred_topics = [tok for tok, _ in counts_0_5.most_common(3)]

    has_early_cut_or_motion = any(
        p.subject_motion > 0.45 or p.controlled_zoom > 0.15 or p.cut_count > 0
        for p in layer2.timeseries_1s[:3]
    )
    has_early_safe_ocr = any(
        obs.time_sec <= 1.5 and obs.in_safe_zone and obs.text != "[VISUAL_TEXT]"
        for obs in ocr_tl
    )

    if len(distinct_0_5) >= 3 and len(set(toks_0_3)) >= 1:
        cohort_status: ClearanceStatus = "PASS"
        cohort_score = min(100, 75 + min(25, (len(distinct_0_5) - 2) * 5))
    elif len(distinct_0_5) >= 1:
        cohort_status = "WARN" if is_english_speech else ("PASS" if len(distinct_0_5) >= 2 else "WARN")
        cohort_score = 52 + min(28, len(distinct_0_5) * 14)
        if cohort_status == "WARN":
            diagnostics.append(
                DiagnosticEvent(
                    code="COHORT_DELAYED_TOPIC_SIGNAL",
                    layer="layer3_cognitive",
                    severity="WARN",
                    title="Your opening topic takes too long to become clear",
                    detail=(
                        f"Only a faint topic cue ({', '.join(inferred_topics)}) shows up in the first 5 seconds. "
                        "Adding a clear 3-word title helps TikTok and Reels find the right audience faster."
                    ),
                    start_sec=0.0,
                    end_sec=min(5.0, meta.duration_sec),
                    capcut_tc_in=seconds_to_capcut_tc(0.0, meta.fps),
                    capcut_tc_out=seconds_to_capcut_tc(min(5.0, meta.duration_sec), meta.fps),
                    capcut_action_recipe=(
                        "In CapCut at 00:00:00: Place a crisp 3–5 word title inside the safe area "
                        "naming exactly what viewers are about to see."
                    ),
                    metrics={"inferred_topics": inferred_topics, "domain_tokens_0_5s": len(distinct_0_5)},
                )
            )
    elif asr.is_non_speech or is_non_english:
        # Non-speech visual demos / non-English clips without English ASR must NOT get false semantic vacuum CRITICAL fails!
        if has_early_cut_or_motion or has_early_safe_ocr:
            cohort_status = "WARN"
            cohort_score = 68
        else:
            cohort_status = "WARN"
            cohort_score = 55
        diagnostics.append(
            DiagnosticEvent(
                code="COHORT_DELAYED_TOPIC_SIGNAL",
                layer="layer3_cognitive",
                severity="WARN",
                title="Add a quick on-screen title in the first 2 seconds",
                detail=(
                    "Without spoken English keywords or an opening title card, platforms take longer "
                    "to figure out which viewers care about this video."
                ),
                start_sec=0.0,
                end_sec=min(3.5, meta.duration_sec),
                capcut_tc_in=seconds_to_capcut_tc(0.0, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(min(3.5, meta.duration_sec), meta.fps),
                capcut_action_recipe=(
                    "In CapCut at 00:00:00: Add a short 3–5 word hook headline inside the safe zone "
                    "so both viewers and the algorithm immediately recognize the topic."
                ),
                metrics={"domain_tokens_0_5s": 0, "language": lang},
            )
        )
    else:
        cohort_status = "FAIL"
        cohort_score = 15
        diagnostics.append(
            DiagnosticEvent(
                code="COHORT_SEMANTIC_VACUUM",
                layer="layer3_cognitive",
                severity="CRITICAL",
                title="Your first 5 seconds don't tell the algorithm who this video is for",
                detail=(
                    "No specific topic words were spoken or shown on screen in the opening 5 seconds. "
                    "Vague intros like 'wait till the end' cause videos to stall with the wrong first viewers."
                ),
                start_sec=0.0,
                end_sec=min(5.0, meta.duration_sec),
                capcut_tc_in=seconds_to_capcut_tc(0.0, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(min(5.0, meta.duration_sec), meta.fps),
                capcut_action_recipe=(
                    "In CapCut at 00:00:00: Trim generic greetings ('hey guys / wait till the end') "
                    "and put a clear 3–5 word topic headline on screen from frame 1."
                ),
                metrics={"domain_tokens_0_5s": 0, "asr_0_5": asr_0_5[:120], "ocr_0_5": ocr_0_5[:120]},
            )
        )

    # ------------------------------------------------------------------
    # 2. 0–3.5s Hook & Visual Grab Scorer (Multilingual & Non-Speech Safe)
    # ------------------------------------------------------------------
    asr_hook, ocr_hook = _window_text(asr, ocr_tl, 0.0, 3.5)
    hook_combined = f"{asr_hook} {ocr_hook}".lower().strip()

    matched_patterns: list[str] = []
    open_loops: list[OpenLoopSpan] = []
    pattern_pts = 0.0

    if is_english_speech or (ocr_hook and lang == "en"):
        for pname, pat, pts in _HOOK_PATTERNS:
            m = pat.search(hook_combined)
            if m:
                matched_patterns.append(pname)
                pattern_pts += pts
                open_loops.append(
                    OpenLoopSpan(
                        loop_type=pname,
                        trigger_phrase=m.group(0),
                        opened_at_sec=round(asr.speech_onset_sec or 0.0, 2),
                        capcut_tc_in=seconds_to_capcut_tc(asr.speech_onset_sec or 0.0, meta.fps),
                        resolved_at_sec=None,
                    )
                )
        pattern_pts = min(35.0, pattern_pts)
    else:
        # Non-speech / non-English visual hook evaluation (action onset + visual title + cuts)
        if has_early_safe_ocr and len(distinct_0_5) >= 2:
            pattern_pts += 22.0
        if has_early_cut_or_motion:
            pattern_pts += 18.0
        pattern_pts = min(35.0, pattern_pts)

    has_face = layer1.safezone_summary.face_presence_ratio >= 0.30
    anchor_pts = 0.0
    if has_early_safe_ocr:
        anchor_pts += 12.0
    if has_face or has_early_cut_or_motion:
        anchor_pts += 8.0
    anchor_pts = min(20.0, anchor_pts)

    stakes_hits = _RE_STAKES_SPECIFICITY.findall(hook_combined) if lang == "en" else []
    stakes_pts = min(
        25.0,
        len(stakes_hits) * 9.0
        + (12.0 if len(set(toks_0_3)) >= 2 else (6.0 if has_early_cut_or_motion and not is_english_speech else 0.0)),
    )

    acoustic_pts = 0.0
    if asr.is_speech_driven:
        if asr.speech_onset_sec is not None and asr.speech_onset_sec <= 0.35:
            acoustic_pts += 10.0
        if prosody.expressiveness_label == "EXPRESSIVE":
            acoustic_pts += 10.0
        elif prosody.expressiveness_label == "NEUTRAL":
            acoustic_pts += 6.0
    else:
        if any(p.spectral_flux >= 0.35 for p in layer2.timeseries_1s[:2]):
            acoustic_pts += 12.0
        if has_early_cut_or_motion:
            acoustic_pts += 10.0

    # Throat-clearing penalty strictly on English speech
    asr_0_25, ocr_0_25 = _window_text(asr, ocr_tl, 0.0, 2.5)
    throat_match = _RE_THROAT_CLEARING.search(f"{asr_0_25} {ocr_0_25}".lower()) if is_english_speech else None
    throat_clearing = throat_match is not None
    throat_penalty = 30.0 if throat_clearing else 0.0
    if throat_clearing:
        tc_out = seconds_to_capcut_tc(min(2.5, meta.duration_sec), meta.fps)
        diagnostics.append(
            DiagnosticEvent(
                code="WEAK_THROAT_CLEARING_HOOK",
                layer="layer3_cognitive",
                severity="HIGH",
                title="Skip the slow greeting — jump straight into the hook",
                detail=(
                    f'Opening with "{throat_match.group(0)}" burns the first 2 seconds. '
                    "Most mobile viewers scroll away before a greeting finishes."
                ),
                start_sec=0.0,
                end_sec=round(min(2.5, meta.duration_sec), 2),
                capcut_tc_in="00:00:00",
                capcut_tc_out=tc_out,
                capcut_action_recipe=(
                    f"In CapCut: Move your playhead right after \"{throat_match.group(0)}\" (near {tc_out}) "
                    "and press 'Q' (Trim Left) so the video starts directly on your main point."
                ),
                metrics={"matched_filler": throat_match.group(0)},
            )
        )

    hook_score = round(max(0.0, min(100.0, pattern_pts + anchor_pts + stakes_pts + acoustic_pts - throat_penalty)), 1)
    if is_english_speech and hook_score < 45.0 and not throat_clearing:
        diagnostics.append(
            DiagnosticEvent(
                code="WEAK_CURIOSITY_HOOK",
                layer="layer3_cognitive",
                severity="HIGH",
                title="Your first 3 seconds need a stronger reason to keep watching",
                detail=(
                    "The opening doesn't create an immediate question or visual surprise, "
                    "so casual scrollers have little reason to stop."
                ),
                start_sec=0.0,
                end_sec=round(min(3.5, meta.duration_sec), 2),
                capcut_tc_in="00:00:00",
                capcut_tc_out=seconds_to_capcut_tc(min(3.5, meta.duration_sec), meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Open on your most interesting visual result or a bold claim "
                    "paired with a short 3–5 word headline inside the safe zone."
                ),
                metrics={"hook_score": hook_score, "matched_patterns": matched_patterns},
            )
        )

    # ------------------------------------------------------------------
    # 3. Middle Re-Hook Escalation & Premature Payoff / Outro Bleed
    # ------------------------------------------------------------------
    pivot_timestamps: list[float] = []
    if is_english_speech and asr.words:
        for i, wt in enumerate(asr.words):
            if wt.start_sec < 3.5:
                continue
            chunk = wt.word.lower()
            if i + 1 < len(asr.words):
                chunk = f"{chunk} {asr.words[i + 1].word.lower()}"
            if _RE_PIVOT_ESCALATION.search(chunk):
                if not pivot_timestamps or (wt.start_sec - pivot_timestamps[-1]) >= 2.0:
                    pivot_timestamps.append(round(wt.start_sec, 2))

    middle_sag_count = 0
    if meta.duration_sec >= 20.0:
        body_end = meta.duration_sec * 0.80
        reset_points = sorted(
            [3.5]
            + [t for t in pivot_timestamps if 3.5 < t < body_end]
            + [c.time_sec for c in layer2.shot_cuts if 3.5 < c.time_sec < body_end]
            + [body_end]
        )
        for i in range(len(reset_points) - 1):
            gap = reset_points[i + 1] - reset_points[i]
            if gap > 9.0:
                seg_lo = int(reset_points[i])
                seg_hi = min(len(layer2.timeseries_1s), int(reset_points[i + 1]) + 1)
                seg_pts = layer2.timeseries_1s[seg_lo:seg_hi]
                flat_sensory = (
                    all(p.controlled_zoom < 0.15 and p.subject_motion < 0.55 for p in seg_pts)
                    if seg_pts
                    else True
                )
                if flat_sensory:
                    middle_sag_count += 1
                    diagnostics.append(
                        DiagnosticEvent(
                            code="MIDDLE_TENSION_SAG",
                            layer="layer3_cognitive",
                            severity="HIGH",
                            title="Middle section drags without a fresh angle or twist",
                            detail=(
                                f"This {gap:.0f}-second stretch stays flat with no new angle, zoom, or story turn, "
                                "where viewers typically lose interest and scroll."
                            ),
                            start_sec=round(reset_points[i], 2),
                            end_sec=round(reset_points[i + 1], 2),
                            capcut_tc_in=seconds_to_capcut_tc(reset_points[i], meta.fps),
                            capcut_tc_out=seconds_to_capcut_tc(reset_points[i + 1], meta.fps),
                            capcut_action_recipe=(
                                "In CapCut: Add a B-roll cutaway, a slight 108% zoom punch-in, "
                                "or tighten the pacing so something fresh lands every 6–8 seconds."
                            ),
                            metrics={"sag_duration_sec": round(gap, 2)},
                        )
                    )

    # Premature Payoff / Outro CTA Bleed (English speech / OCR only)
    premature_payoff = False
    cta_start_sec: float | None = None
    if is_english_speech and asr.words:
        for i in range(len(asr.words)):
            phrase = " ".join(w.word.lower() for w in asr.words[i : i + 6])
            if _RE_CLOSURE_CTA.search(phrase):
                cta_start_sec = asr.words[i].start_sec
                break
    elif lang == "en" and _RE_CLOSURE_CTA.search(full_ocr):
        for obs in ocr_tl:
            if _RE_CLOSURE_CTA.search(obs.text.lower()):
                cta_start_sec = obs.time_sec
                break

    if cta_start_sec is not None:
        cutoff = max(meta.duration_sec - 2.5, meta.duration_sec * 0.82)
        if cta_start_sec < cutoff and (meta.duration_sec - cta_start_sec) > 2.2:
            premature_payoff = True
            for lp in open_loops:
                lp.resolved_at_sec = round(cta_start_sec, 2)
            tc_cut = seconds_to_capcut_tc(cta_start_sec, meta.fps)
            diagnostics.append(
                DiagnosticEvent(
                    code="PREMATURE_PAYOFF_OR_OUTRO_BLEED",
                    layer="layer3_cognitive",
                    severity="HIGH",
                    title="Ending wrap-up starts too early — viewers will swipe before it finishes",
                    detail=(
                        f"Outro words start at {tc_cut} with {meta.duration_sec - cta_start_sec:.1f}s still left. "
                        "The second viewers hear 'thanks for watching' or 'follow for more', they swipe."
                    ),
                    start_sec=round(cta_start_sec, 2),
                    end_sec=meta.duration_sec,
                    capcut_tc_in=tc_cut,
                    capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                    capcut_action_recipe=(
                        f"In CapCut: Place playhead at {tc_cut} right after your last strong point "
                        "and press 'W' (Trim Right) so the video ends crisply and loops."
                    ),
                    metrics={
                        "cta_start_sec": round(cta_start_sec, 2),
                        "remaining_sec": round(meta.duration_sec - cta_start_sec, 2),
                    },
                )
            )

    if open_loops and not premature_payoff:
        for lp in open_loops:
            lp.resolved_at_sec = round(max(0.0, meta.duration_sec - 0.5), 2)

    save_triggers = sorted(set(m.group(0).strip() for m in _RE_SAVE_UTILITY.finditer(full_text)))[:5] if lang == "en" else []
    share_triggers = sorted(set(m.group(0).strip() for m in _RE_SHARE_IDENTITY.finditer(full_text)))[:5] if lang == "en" else []
    if is_english_speech and not save_triggers and not share_triggers:
        diagnostics.append(
            DiagnosticEvent(
                code="MISSING_SHARE_OR_SAVE_TRIGGER",
                layer="layer3_cognitive",
                severity="WARN",
                title="Give viewers one quick reason to Save or Share this",
                detail=(
                    "Strong watch time gets your clip tested, while saves and shares push it further. "
                    "A short takeaway card or bold opinion makes viewers hit Save or send it to a friend."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in="00:00:00",
                capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Add a clean 3-bullet summary card people will want to Save, "
                    "or sharpen your punchline so viewers share it."
                ),
            )
        )

    esc_score = 72.0
    esc_score += min(18.0, len(pivot_timestamps) * 7.0)
    if save_triggers or share_triggers:
        esc_score += 8.0
    if is_english_speech and not open_loops and hook_score < 45.0:
        esc_score -= 18.0
    esc_score -= middle_sag_count * 20.0
    if premature_payoff:
        esc_score -= 28.0
    esc_score = round(max(0.0, min(100.0, esc_score)), 1)

    report = NarrativeReport(
        cohort_status=cohort_status,
        cohort_score=int(round(cohort_score)),
        inferred_3s_cohort_topics=inferred_topics,
        domain_token_count_0_5s=len(distinct_0_5),
        hook_score=hook_score,
        hook_patterns_matched=matched_patterns,
        throat_clearing_detected=throat_clearing,
        escalation_score=esc_score,
        pivot_timestamps=pivot_timestamps,
        open_loops=open_loops,
        premature_payoff_detected=premature_payoff,
        share_triggers=share_triggers,
        save_triggers=save_triggers,
    )
    return report, diagnostics
