"""P10: build the static site from the published cards.

Every page is generated from data/cards/<DATE>/cards.json and the gate report,
so adding cards only means running the card gates again and then this build.
Question pages appear on their own once a topic reaches MIN_QUESTION cards.

Usage: python -m tested.site [--snapshot DATE] [--out DIR]
Writes the site to site/ (index.html, explore.html, method.html, q/*.html,
trial/*.html, assets/, data/). Cards listed in suppress.txt are taken off the
site and their pages become "removed" notices, so old links keep working.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import re
import shutil
from pathlib import Path

from .ingest import DATA, latest_snapshot
from .text import COUNT_DOSE, DOSE

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
STATIC = ROOT / "static"  # files copied as-is into site/assets (preview image, icon)
SITE_URL = "https://the-untold-clinical-trials.vercel.app"  # link previews need full addresses
OG_V = hashlib.sha256((STATIC / "og.png").read_bytes()).hexdigest()[:8] if (STATIC / "og.png").exists() else "1"
SUPPRESS = ROOT / "suppress.txt"
NAME = "The Untold Clinical Trials"
TAGLINE = "Old drugs and everyday things, tested for new conditions"
MIN_QUESTION = 8
DISCLAIMER = "For curiosity and education only. Not medical advice. Talk to a clinician before changing any treatment."

LABELS = {
    "Single study, effect reported": ("e", "pill-e", "One study ran a statistical test on its main measure and reported a difference between groups. It has not been repeated yet."),
    "Single study, no effect found": ("n", "pill-n", "One study ran a statistical test on its main measure and found no clear difference between groups."),
    "Unclear": ("u", "pill-u", "The trial posted no usable statistical test of its main measure, or posted no results, so we can't say what it found."),
    "Still being tested": ("s", "pill-s", "The trial is still running, so there are no results yet. We show what is being tested and when results are expected."),
}
UPCOMING = "Still being tested"


def is_up(c: dict) -> bool:
    return c["label"] == UPCOMING

# Question pages. `terms` pick cards (whole-word prefixes, matched on the
# card's conditions and text); `say` are everyday words that send a search here.
QUESTIONS = [
    ("memory", "memory and dementia", ["dementia", "alzheimer", "cognitive impair", "cognitive decline", "cognitive dysfunction", "cognitive function", "cognition", "memory", "tauopath", "thinking"], ["memory", "forgetful", "forgetting", "thinking", "brain fog", "dementia"]),
    ("mood", "depression and mood", ["depress", "bipolar", "mania", "mood", "personality disorder"], ["depression", "depressed", "sad", "mood", "low mood"]),
    ("psychosis", "schizophrenia and psychosis", ["schizophren", "psychos", "psychotic", "schizoaffective"], ["psychosis", "voices", "hallucinations"]),
    ("adhd", "ADHD, OCD and autism", ["adhd", "attention deficit", "obsessive", "autis", "tourette", "tic disorder"], ["adhd", "ocd", "autism", "focus", "attention"]),
    ("anxiety", "anxiety, stress and trauma", ["anxiety", "panic", "stress disorder", "posttraumatic", "post-traumatic", "ptsd", "fear"], ["anxiety", "anxious", "stress", "worry", "panic", "trauma"]),
    ("addiction", "addiction and heavy drinking", ["alcoholism", "alcohol use", "alcohol depend", "alcohol-related", "heavy drink", "unhealthy alcohol", "cocaine", "smoking cessation", "quit smok", "nicotine depend", "cigarette", "opioid use", "opioid-related", "drug addiction", "substance use", "methamphetamine", "cannabis use", "tobacco", "substance-related", "marijuana", "heroin", "gambling"], ["addiction", "addicted", "drinking", "drugs", "quit"]),
    ("pain", "pain", ["pain", "arthralgia", "fibromyalgia", "migraine", "headache", "neuralgia", "mucositis", "neuropath", "sciatica", "radiculopathy"], ["pain", "ache", "aches", "hurts", "sore"]),
    ("sleep", "sleep", ["sleep", "insomnia", "apnea", "apnoea", "dyssomnia", "narcolep", "restless legs"], ["sleep", "cant sleep", "tired", "snoring"]),
    ("heart", "the heart and circulation", ["heart", "cardiac", "coronary", "myocardial", "atrial", "arrhythm", "angina", "hypertension", "blood pressure", "arterial", "vascular", "aortic", "valve", "cardiomyopath", "cholesterol", "hypercholesterol", "lipid", "syncope", "faint", "cardiovascular", "lymphedema", "lymphoedema", "hyperlipid", "dyslipid", "hypercholesterol", "orthostatic", "tachycardia", "claudication", "ischemia", "ischaemia", "aneurysm", "limb-threatening"], ["heart", "circulation", "cardiac", "blood pressure"]),
    ("lungs", "lungs and breathing", ["lung", "pulmonary", "asthma", "copd", "respiratory", "breath", "dyspnea", "pneumonia", "fibrosis"], ["lungs", "breathing", "breathless", "cough"]),
    ("infections", "infections and viruses", ["infect", "covid", "coronavirus", "sars", "hiv", "hepatitis", "influenza", "sepsis", "virus", "viral", "bacterial", "parasit", "giardia", "mosquito", "malaria", "septic", "zoster", "herpes", "shingles", "tubercul", "syphilis", "rabies", "anthrax", "smallpox", "dengue", "lassa", "bacterem", "pharyngitis", "sinusitis"], ["infection", "infections", "virus", "viruses", "germs"]),
    ("metabolism", "diabetes and weight", ["diabet", "obes", "overweight", "weight", "insulin", "metabolic", "glucose", "overnutrition", "vitamin d deficien", "hyperglyc", "prediabet", "malnutrition"], ["weight", "blood sugar", "metabolism", "fat"]),
    ("cancer", "cancer", ["cancer", "neoplasm", "tumor", "tumour", "carcinoma", "lymphoma", "leukemia", "leukaemia", "glioma", "myeloma", "melanoma", "sarcoma", "glioblastoma", "meningioma", "mesothelioma", "myelodysplastic", "macroglobulin", "myelofibrosis", "amyloidosis", "myeloprolif"], ["cancer", "tumor", "tumour", "chemo", "chemotherapy"]),
    ("brain", "stroke, MS and other nerve diseases", ["stroke", "multiple sclerosis", "parkinson", "amyotrophic", "spinal cord", "brain injur", "epilep", "cerebral", "hemorrhage", "huntington", "demyelinat", "subdural", "myasthenia", "guillain", "neuromyelitis", "aphasia", "seizure", "stutter", "fluency disorder"], ["nerves", "nerve", "brain"]),
    ("gut", "the gut and liver", ["bowel", "colitis", "crohn", "liver", "hepat", "gastr", "intestin", "steatohep", "esophag", "reflux", "cirrhosis", "pancrea", "constipation", "cholang", "bile", "biliary", "hemorrhoid", "haemorrhoid", "ileus", "vomiting", "nausea", "duoden", "peptic"], ["stomach", "gut", "bowel", "digestion", "tummy"]),
    ("skin", "skin, hair and wounds", ["skin", "dermat", "psoria", "keratos", "leg ulcer", "venous ulcer", "foot ulcer", "pressure ulcer", "diabetic foot", "acne", "vitiligo", "alopecia", "hair loss", "rosacea", "wound", "burns", "burn scar", "burn injur", "keloid", "hypertrophic scar", "itch", "prurit", "hidradenitis", "scleroderma", "melasma", "melanosis", "cellulite"], ["skin", "rash", "hair", "wounds", "scars", "itch"]),
    ("eyes", "eyes and ears", ["eye", "retin", "macular", "glaucoma", "vision", "uveitis", "cataract", "ocular", "hearing", "tinnitus", "meniere", "vertigo", "deaf", "presbyop"], ["eyes", "vision", "ears", "hearing", "tinnitus"]),
    ("kidneys", "kidneys, bladder and prostate", ["kidney", "renal", "urin", "prostat", "bladder", "nephr", "urolog", "cystitis", "incontinence", "nocturia", "ureter"], ["kidneys", "peeing", "urine"]),
    ("periods", "endometriosis, periods and pelvic pain", ["endometrio", "dysmenorr", "menstru", "period pain", "pelvic pain", "adenomyo", "premenstrual", "menorrhag", "vulvodyn", "uterine fibroid", "leiomyoma"], ["endometriosis", "periods", "period pain", "cramps", "pelvic pain", "pms"]),
    ("hormones", "sex, fertility and hormones", ["sperm", "infertil", "fertility", "menopaus", "erectile", "contracept", "testosterone", "hypogonad", "oligosperm", "vagin", "polycystic ovar", "menstru", "thyroid", "graves", "ejaculat", "sexual dysfunction", "female genital", "hot flash", "hot flush", "acromegal", "parathyroid"], ["fertility", "hormones", "sex", "periods"]),
    ("immune", "arthritis, lupus and immune diseases", ["arthritis", "lupus", "rheumat", "autoimmun", "psoriatic", "sjogren", "vasculitis", "scleroderma", "systemic sclerosis", "sarcoid", "arteritis", "spondyl", "gout", "graft vs host", "graft versus host", "graft-versus-host"], ["immune", "autoimmune", "joints"]),
    ("blood", "blood disorders and clotting", ["anemia", "anaemia", "sickle", "thalass", "hemophil", "haemophil", "thrombo", "platelet", "bleeding", "iron deficien", "neutropen", "embolism", "telangiectasia", "epistaxis", "nosebleed"], ["blood", "anaemia", "anemia", "clots", "bleeding"]),
    ("bones", "bones, muscles and joints", ["osteopor", "fracture", "sarcopen", "bone density", "bone loss", "bone mineral", "muscle wasting", "muscle mass", "muscle strength", "tendin", "tendon", "osteoarth", "frailty", "rotator cuff", "low back", "fasciitis", "tennis elbow", "epicondyl", "bursitis", "carpal tunnel", "cruciate", "ankle", "shoulder", "piriformis", "torticollis"], ["bones", "muscles", "joints", "fracture", "back"]),
    ("surgery", "surgery, anaesthesia and intensive care", ["postoperative", "post-operative", "perioperative", "anesthes", "anaesthes", "intensive care", "critical illness", "critically ill", "delirium", "mechanical ventilat", "surgical site", "after surgery", "gynaecological surgery", "gynecological surgery", "hernia"], ["surgery", "operation", "anaesthesia", "anesthesia", "icu"]),
    ("mouth", "teeth and mouth", ["dental", "periodont", "gingiv", "tooth", "teeth", "caries", "oral mucos", "xerostomia", "dry mouth", "oral lichen", "mouth", "temporomandibular", "jaw", "dentin"], ["teeth", "tooth", "gums", "mouth", "dentist"]),
    ("allergy", "allergies and eczema", ["allerg", "urticaria", "eczema", "anaphyla", "rhinitis", "atopic", "hives", "nasal polyp"], ["allergy", "allergies", "eczema", "hives", "hay fever"]),
]

# Short forms people type, matched as text.
ALIAS = {"ms": "multiple sclerosis", "als": "amyotrophic", "parkinsons": "parkinson", "alzheimers": "alzheimer",
         "ptsd": "post-traumatic", "ibs": "irritable bowel", "copd": "chronic obstructive", "flu": "influenza",
         "viagra": "sildenafil", "ritalin": "methylphenidate", "botox": "botulinum", "tylenol": "paracetamol",
         "heart attack": "myocardial infarction", "fatty liver": "steatohepatitis", "weed": "cannabis", "marijuana": "cannabis"}

STOP = set("what whats what's has have been is are was were tried tested try test for the a an of to in on with and or my i me can does do did about any anything people things thing that this treat treatment treatments help cure".split())

CSS = """
:root{--bg:#C9D4E0;--bg2:#BCC9D7;--card:#FFFFFF;--line:#B0BFCF;--line2:#9AAABD;
--ink:#141821;--ink2:#232A36;--ink3:#3A4352;--mute:#4A5363;
--accent:#1B2B4B;--accent-soft:#E3E9F1;--accent-line:#A9B8CC;--accent-deep:#0F1A30;
--gold:#B39A55;--gold-ink:#5A4920;--display:'Inter Tight',Inter,system-ui,sans-serif;
--shadow:0 1px 2px rgba(14,17,22,.04),0 8px 24px rgba(14,17,22,.06);color-scheme:light}
*{box-sizing:border-box;min-width:0}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%;scroll-behavior:smooth;background:var(--bg);scroll-padding-top:90px}
body{margin:0;background:var(--bg);color:var(--ink);font-family:Inter,system-ui,sans-serif;line-height:1.55;-webkit-font-smoothing:antialiased;overflow-x:clip}
::selection{background:var(--accent-soft);color:var(--accent-deep)}
a{color:var(--accent);text-underline-offset:3px;text-decoration-thickness:1px}a:hover{color:var(--accent-deep)}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:6px}
.wrap{max-width:860px;margin:0 auto;padding:0 32px}
.wide{max-width:1200px;margin:0 auto;padding:0 32px}
.num{font-variant-numeric:tabular-nums}
.page{min-height:100vh;display:flex;flex-direction:column}
main{flex:1}
.skip{position:absolute;left:-999px}.skip:focus{left:16px;top:8px;background:var(--accent);color:#fff;padding:8px 12px;z-index:99}
header.top{position:sticky;top:0;z-index:50;background:rgba(201,212,224,.9);backdrop-filter:saturate(1.4) blur(14px);-webkit-backdrop-filter:saturate(1.4) blur(14px);border-bottom:1px solid var(--line)}
header.top .wide{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 24px;padding-top:14px;padding-bottom:14px}
.brand{display:inline-flex;align-items:center;gap:10px;color:var(--ink);text-decoration:none;font-family:var(--display);font-size:20px;font-weight:600;letter-spacing:-0.02em}
.brand i{width:10px;height:10px;border-radius:2px;background:var(--gold);transform:rotate(45deg)}
.brand:hover{color:var(--ink)}
.mainnav{display:flex;flex-wrap:wrap;gap:4px}
.nav{color:var(--ink3);text-decoration:none;font-weight:500;font-size:15px;padding:8px 14px;border-radius:8px}
.nav:hover{color:var(--ink);background:var(--bg2)}
.nav[aria-current]{color:var(--accent);background:var(--accent-soft)}
.notice{background:var(--bg2);border-bottom:1px solid var(--line);font-size:13.5px;color:var(--ink2)}
.notice .wide{padding-top:9px;padding-bottom:9px;display:flex;gap:10px;align-items:baseline}
.notice b{font-weight:600;color:var(--ink)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:48px;padding:0 22px;border-radius:10px;font-weight:600;text-decoration:none;font-size:15px;border:0;cursor:pointer;font-family:inherit;transition:background .2s,box-shadow .2s}
.btn-dark{background:var(--accent);color:#fff}.btn-dark:hover{background:var(--accent-deep);color:#fff;box-shadow:0 8px 20px rgba(27,43,75,.22)}
.btn-line{border:1px solid var(--line2);color:var(--ink);background:#fff}.btn-line:hover{border-color:var(--ink);color:var(--ink)}
.pill{display:inline-block;align-self:flex-start;font-size:12px;font-weight:600;padding:5px 11px;border-radius:6px;line-height:1.3;letter-spacing:.03em;text-transform:uppercase}
.pill-e{background:var(--accent);color:#fff}
.pill-n{background:var(--accent-soft);color:var(--accent-deep);border:1px solid var(--accent-line);padding:4px 11px}
.pill-u{background:#fff;color:var(--mute);border:1px solid var(--line2);padding:4px 11px}
.pill-s{background:transparent;color:var(--gold-ink);border:1px dashed var(--gold);padding:4px 11px}
.upnote{margin-top:28px;padding:18px 22px;border:1px dashed var(--gold);border-radius:14px;background:#fff;display:grid;gap:6px}
.card{position:relative;display:flex;flex-direction:column;gap:12px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px;text-decoration:none;color:var(--ink);box-shadow:var(--shadow);transition:transform .25s,border-color .25s,box-shadow .25s}
.card:hover{border-color:var(--accent-line);color:var(--ink);transform:translateY(-3px);box-shadow:0 2px 4px rgba(14,17,22,.04),0 18px 40px rgba(14,17,22,.10)}
.card h3{margin:0;font-family:var(--display);font-weight:600;font-size:21px;line-height:1.24;letter-spacing:-0.02em}
.card p{margin:0;font-size:15px;line-height:1.55;color:var(--ink3)}
.card .meta{margin-top:auto;font-size:13px;color:var(--mute);font-variant-numeric:tabular-nums}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:18px}
.kicker{font-size:12px;font-weight:600;letter-spacing:.12em;text-transform:uppercase;color:var(--gold-ink)}
.eyebrow{display:inline-flex;align-items:center;gap:10px;font-size:13px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--gold-ink)}
.eyebrow b{width:24px;height:1px;background:var(--gold)}
.h-xl{margin:0;font-family:var(--display);font-weight:600;font-size:clamp(32px,4.4vw,54px);line-height:1.06;letter-spacing:-0.04em}
.h-l{margin:0;font-family:var(--display);font-weight:600;font-size:clamp(26px,3vw,36px);line-height:1.12;letter-spacing:-0.03em}
.body{margin:0;font-size:18px;line-height:1.7;color:var(--ink2)}
.small{font-size:14px;line-height:1.55;color:var(--mute)}
.sechead{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:16px 32px;margin-bottom:56px}
.sechead>div{display:flex;flex-direction:column;gap:12px;max-width:640px}
section.band{padding:88px 0 0}
.ac{color:var(--accent);text-decoration:underline;text-decoration-color:var(--gold);text-decoration-thickness:.09em;text-underline-offset:.14em;text-decoration-skip-ink:none}
.search{width:100%;max-width:640px;display:flex;gap:8px;background:#fff;border:1px solid var(--line2);border-radius:12px;padding:6px 6px 6px 20px;box-shadow:var(--shadow);transition:border-color .2s,box-shadow .2s}
.search:focus-within{border-color:var(--accent);box-shadow:0 0 0 4px var(--accent-soft)}
.search input{flex:1;min-width:0;border:0;outline:none;font:inherit;font-size:17px;background:transparent;color:var(--ink);min-height:46px}
.search input::placeholder{color:var(--mute)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{display:inline-flex;align-items:center;min-height:40px;padding:0 15px;border-radius:8px;border:1px solid var(--line2);background:#fff;font:inherit;font-size:14px;color:var(--ink2);cursor:pointer;text-decoration:none;transition:border-color .15s,background .15s}
.chip:hover{border-color:var(--ink3);color:var(--ink)}
.chip[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:#fff;font-weight:600}
select.sel{min-height:44px;font:inherit;font-size:16px;padding:0 12px;border-radius:8px;border:1px solid var(--line2);background:#fff;color:var(--ink)}
.filters{display:grid;gap:16px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px 24px;box-shadow:var(--shadow)}
.filters .row{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center}
.filters .lab{font-size:12px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--mute);min-width:96px}
/* home */
.hero{position:relative;padding:80px 0 56px}
.hero-grid{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);gap:48px;align-items:center}
.hero-copy{display:flex;flex-direction:column;gap:24px}
.hero-h{margin:0;font-family:var(--display);font-weight:600;font-size:clamp(40px,5.8vw,78px);line-height:1.02;letter-spacing:-0.045em}
.lede{margin:0;font-size:clamp(17px,1.6vw,20px);line-height:1.6;color:var(--ink3);max-width:560px}
.float-stack{position:relative;height:640px}
.fwrap{position:absolute;width:min(310px,60%);will-change:transform}
.fcard{display:flex;flex-direction:column;gap:8px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px 22px;text-decoration:none;color:var(--ink);box-shadow:0 2px 4px rgba(14,17,22,.04),0 20px 44px rgba(14,17,22,.10);animation:bob 9s ease-in-out infinite;transition:border-color .2s}
.fcard:hover{border-color:var(--accent-line);color:var(--ink)}
.fcard strong{font-family:var(--display);font-weight:600;font-size:18px;line-height:1.25;letter-spacing:-0.015em}
.fcard span{font-size:14px;line-height:1.5;color:var(--ink3)}
.fcard .yr{font-size:11px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--gold-ink)}
.fwrap:nth-child(1){top:0;left:0}
.fwrap:nth-child(2){top:150px;right:0}.fwrap:nth-child(2) .fcard{animation-duration:11s;animation-delay:-3s}
.fwrap:nth-child(3){top:320px;left:3%}.fwrap:nth-child(3) .fcard{animation-duration:10s;animation-delay:-6s}
.fwrap:nth-child(4){top:430px;right:2%}.fwrap:nth-child(4) .fcard{animation-duration:12s;animation-delay:-2s}
@keyframes bob{0%,100%{translate:0 0}50%{translate:0 -10px}}
.home-filters{position:relative;z-index:3;display:flex;flex-direction:column;gap:18px;margin-top:72px}
.results{margin-top:8px;display:flex;flex-direction:column;gap:14px}
.results .count{font-size:14px;color:var(--mute)}
.pcols{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px;align-items:start}
.pcol{display:flex;flex-direction:column;gap:18px;will-change:transform}
.pcol:nth-child(2){margin-top:56px}
.qgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px}
.qtile{display:flex;flex-direction:column;gap:6px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px 22px;text-decoration:none;color:var(--ink);box-shadow:var(--shadow);transition:transform .25s,border-color .25s}
.qtile:hover{border-color:var(--accent-line);color:var(--ink);transform:translateY(-3px)}
.qtile strong{font-family:var(--display);font-weight:600;font-size:18px;line-height:1.25;letter-spacing:-0.015em}
.qtile span{font-size:14px;color:var(--mute);font-variant-numeric:tabular-nums}
.bento{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));grid-auto-rows:minmax(180px,auto);gap:16px}
.bento>*{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:26px;display:flex;flex-direction:column;gap:10px;color:var(--ink);box-shadow:var(--shadow);text-decoration:none;transition:border-color .2s,transform .25s}
.bento a:hover{border-color:var(--accent-line);color:var(--ink);transform:translateY(-3px)}
.bento .w2{grid-column:span 2}
.bento .n{font-family:var(--display);font-weight:600;font-size:clamp(44px,5.4vw,72px);line-height:1;letter-spacing:-0.045em;margin-top:auto;font-variant-numeric:tabular-nums}
.bento p{margin:0;font-size:15.5px;line-height:1.55;color:var(--ink3)}
.bento .hl{background:var(--accent);border-color:var(--accent);color:#fff}.bento .hl .kicker{color:#D4BF88}.bento .hl p{color:rgba(255,255,255,.85)}.bento .hl:hover{color:#fff}
.bento .soft{background:var(--bg2)}
.cta{border-radius:20px;padding:56px;background:var(--accent);color:#fff;display:flex;flex-wrap:wrap;gap:24px 40px;align-items:center;justify-content:space-between}
.cta h2{margin:0;font-family:var(--display);font-weight:600;font-size:clamp(28px,3.4vw,42px);line-height:1.08;letter-spacing:-0.035em;max-width:640px}
.cta p{margin:12px 0 0;font-size:17px;max-width:600px;color:#B8C3D3}
.cta .btn{background:#fff;color:var(--ink)}.cta .btn:hover{background:var(--accent-soft);color:var(--ink)}
/* trial page */
.trial-head{padding:56px 0 8px;display:flex;flex-direction:column;gap:18px}
.crumb{font-size:14px;color:var(--mute)}.crumb a{color:var(--mute)}
.why-s{background:var(--accent-soft);border:1px solid var(--accent-line);border-radius:14px;padding:20px 24px;display:flex;flex-direction:column;gap:6px}
.why-s p{margin:0;font-size:17px;line-height:1.6;color:var(--ink)}
.fields{margin:36px 0 0;display:flex;flex-direction:column;gap:0}
.fields>div{display:grid;grid-template-columns:200px minmax(0,1fr);gap:24px;padding:22px 0;border-top:1px solid var(--line)}
.fields dt{font-size:12px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--gold-ink);padding-top:4px}
.fields dd{margin:0;font-size:18px;line-height:1.65;color:var(--ink2)}
.facts{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:0;background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow);margin-top:36px}
.facts div{padding:18px 20px;display:flex;flex-direction:column;gap:4px}
.facts div+div{border-left:1px solid var(--line)}
.facts .v{font-family:var(--display);font-weight:600;font-size:24px;letter-spacing:-0.02em;font-variant-numeric:tabular-nums}
.facts .k{font-size:13px;color:var(--mute)}
.box{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px 28px}
.prose h2{font-family:var(--display);font-weight:600;font-size:28px;letter-spacing:-0.03em;line-height:1.15;margin:56px 0 14px}
.prose p,.prose li{font-size:17px;line-height:1.7;color:var(--ink2)}
.prose li{margin:6px 0}
table.tech{width:100%;border-collapse:collapse;font-size:15px}
table.tech th,table.tech td{text-align:left;vertical-align:top;padding:10px 12px;border-bottom:1px solid var(--line)}
table.tech th{color:var(--mute);font-weight:600;font-size:12px;letter-spacing:.08em;text-transform:uppercase}
table.tech td.n,table.tech th.n{text-align:right;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}
.qbox{margin-top:30px;background:var(--accent-soft);border:1px solid var(--accent-line);border-radius:14px;padding:22px 26px}
.qbox p{margin:6px 0 0;font-family:var(--display);font-weight:600;font-size:23px;line-height:1.35;letter-spacing:-0.02em;color:var(--accent-deep)}
.res{margin-top:28px;display:grid;gap:12px}
.res h3{margin:0;font-family:var(--display);font-weight:600;font-size:19px;letter-spacing:-0.02em;line-height:1.35}
.rbar{display:grid;grid-template-columns:minmax(110px,260px) minmax(0,1fr) auto;gap:14px;align-items:center;font-size:15px;padding:6px 0}
.rbar .t{height:18px;background:var(--bg2);border-radius:5px;overflow:hidden}.rbar .t div{height:100%;background:var(--accent);border-radius:5px}
.rbar .v{font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}
.rbar.nobar{grid-template-columns:minmax(110px,260px) auto}
@media (max-width:640px){.rbar,.rbar.nobar{grid-template-columns:minmax(0,1fr) auto;row-gap:6px}.rbar .t{grid-column:1/-1;grid-row:2}.rbar .v{white-space:normal;text-align:right}.rtab th,.rtab td{padding-right:8px}.res{padding:20px 18px}}
.rtab{width:100%;border-collapse:collapse;font-size:15px}.rtab th,.rtab td{text-align:left;padding:9px 10px 9px 0;border-top:1px solid var(--line);vertical-align:top}
.rtab th{font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--mute);border-top:0}
.rtab td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
.quote{margin:8px 0 0;padding-left:18px;border-left:3px solid var(--gold);font-size:16px;line-height:1.65;color:var(--ink2)}
.rwords{margin-top:24px;display:grid;gap:8px;padding:0 4px}
.rwords .quote{margin:0;font-size:16px}
.direction{display:block;margin-top:8px;color:var(--accent-deep);font-weight:600}
.hbar{display:grid;grid-template-columns:minmax(120px,220px) 1fr 56px;gap:14px;align-items:center;font-size:15px;margin:10px 0}
.hbar .t{height:20px;background:var(--bg2);border-radius:5px;overflow:hidden}.hbar .t div{height:100%;background:var(--accent);border-radius:5px}
.hbar .v{font-weight:600;text-align:right;font-variant-numeric:tabular-nums}
footer.site{margin-top:120px;border-top:1px solid var(--line);background:var(--bg2)}
footer.site .wide{padding-top:36px;padding-bottom:44px;display:flex;flex-wrap:wrap;gap:16px 32px;justify-content:space-between;align-items:flex-start}
.js .reveal{opacity:0;transform:translateY(20px);transition:opacity .7s cubic-bezier(.2,.7,.2,1),transform .7s cubic-bezier(.2,.7,.2,1)}
.js .reveal.in{opacity:1;transform:none}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important;scroll-behavior:auto!important}.js .reveal{opacity:1;transform:none}}
@media (max-width:980px){.hero-grid{grid-template-columns:1fr}.float-stack{height:auto;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.fwrap{position:static;width:auto}.fwrap .fcard{animation:none}.fwrap:nth-child(n+3){display:none}.facts{grid-template-columns:repeat(3,minmax(0,1fr))}.facts div:nth-child(4){border-left:0}.facts div:nth-child(n+4){border-top:1px solid var(--line)}}
@media (max-width:900px){.bento{grid-template-columns:repeat(2,minmax(0,1fr))}.pcols{grid-template-columns:repeat(2,minmax(0,1fr))}.pcol:nth-child(3){display:none}}
@media (max-width:700px){.wrap,.wide{padding:0 16px}.hero{padding:44px 0 36px}.float-stack{grid-template-columns:1fr}.fwrap:nth-child(n+2){display:none}

.bento{grid-template-columns:1fr}.bento .w2{grid-column:auto}.cta{padding:32px 24px}.pcols{grid-template-columns:1fr}.pcol:nth-child(2){margin-top:0}
.fields>div{grid-template-columns:1fr;gap:6px}.facts{grid-template-columns:repeat(2,minmax(0,1fr))}.facts div{border-left:0!important;border-top:1px solid var(--line)}.facts div:nth-child(-n+2){border-top:0}
.hbar{grid-template-columns:1fr 48px}.hbar .t{grid-column:1/-1;grid-row:2}section.band{padding-top:64px}
.nav{padding:6px 12px;font-size:14px;white-space:nowrap}header.top .wide{padding-top:12px;padding-bottom:10px;gap:8px}.mainnav{flex-wrap:nowrap;overflow-x:auto;width:calc(100% + 32px);margin:0 -16px;padding:0 16px 2px;scrollbar-width:none}.brand{font-size:18px}}
"""

SITE_JS = r"""
(function(){
  var d = document.documentElement;
  if (!('IntersectionObserver' in window) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  d.classList.add('js');
  var io = new IntersectionObserver(function(es){es.forEach(function(x){if(x.isIntersecting){x.target.classList.add('in');io.unobserve(x.target);}});}, {rootMargin:'0px 0px -8% 0px'});
  document.querySelectorAll('.reveal').forEach(function(el){io.observe(el);});
  var par = [].slice.call(document.querySelectorAll('[data-speed]')), ticking = false;
  function move(){
    ticking = false;
    var vh = innerHeight, on = innerWidth > 980;
    par.forEach(function(el){
      if (!on) { el.style.transform = ''; return; }
      var r = el.parentElement.getBoundingClientRect(), mid = r.top + r.height / 2 - vh / 2;
      el.style.transform = 'translate3d(0,' + (mid * parseFloat(el.dataset.speed)).toFixed(1) + 'px,0)';
    });
  }
  if (par.length) {
    addEventListener('scroll', function(){ if (!ticking) { ticking = true; requestAnimationFrame(move); } }, {passive:true});
    addEventListener('resize', move); move();
  }
})();
"""

# Search runs in the browser over assets/index.json. Every word the visitor
# types must match the card (a word prefix in its text, or a question topic
# that the word is an everyday name for). Results rank by surprise.
SEARCH_JS = r"""
(function(){
  var root = document.getElementById('finder'); if (!root) return;
  var up = root.dataset.up || '', full = root.dataset.full === '1';
  var q = document.getElementById('q'), list = document.getElementById('list'), count = document.getElementById('count'),
      more = document.getElementById('more'), dym = document.getElementById('dym');
  var data = [], meta = {}, step = full ? 30 : 6, shown = step, state = {l: '', s: '', y: '', t: '', c: ''};
  function filtering(){ return Object.keys(state).some(function(k){ return state[k]; }); }
  var LABEL = {};
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function words(s){
    s = s.toLowerCase().replace(/[’']/g, '').replace(/[^a-z0-9\s-]/g, ' ');
    var out = [], syn = meta.syn || {}, stop = meta.stop || [];
    Object.keys(syn).concat(Object.keys(meta.alias || {})).forEach(function(k){ if (k.indexOf(' ') > 0 && s.indexOf(k) >= 0) { out.push(k); s = s.split(k).join(' '); } });
    s.split(/\s+/).forEach(function(w){ if (w && stop.indexOf(w) < 0) out.push(w); });
    return out;
  }
  function hasWord(k, w){ return (' ' + k).indexOf(' ' + w) >= 0 || (w.length > 3 && /s$/.test(w) && (' ' + k).indexOf(' ' + w.slice(0, -1)) >= 0); }
  function match(d, ws){
    if (state.l && d.l !== state.l) return false;
    if (state.t && d.t.indexOf(state.t) < 0) return false;
    if (state.c && d.c !== state.c) return false;
    if (state.s === 's' && !(d.p < 50)) return false;
    if (state.s === 'm' && !(d.p >= 50 && d.p < 200)) return false;
    if (state.s === 'l' && !(d.p >= 200)) return false;
    if (state.y === 'a' && !(d.y && d.y < 2010)) return false;
    if (state.y === 'b' && !(d.y >= 2010 && d.y < 2020)) return false;
    if (state.y === 'c' && !(d.y >= 2020)) return false;
    var syn = meta.syn || {};
    for (var i = 0; i < ws.length; i++) {
      var w = ws[i], topics = syn[w] || [];
      if (hasWord(d.k, w)) continue;
      if ((meta.alias || {})[w] && hasWord(d.k, meta.alias[w])) continue;
      if (topics.some(function(t){ return d.t.indexOf(t) >= 0; })) continue;
      return false;
    }
    return true;
  }
  function card(d){
    var L = LABEL[d.l] || ['', 'pill-u'];
    var m = d.up ? esc(d.cn) + ' · ' + d.p.toLocaleString() + ' people' + (d.pl ? ' planned' : '') + (d.ey ? ' · results expected ' + d.ey : '')
                 : esc(d.cn) + ' · ' + d.p.toLocaleString() + ' people' + (d.y ? ' · ' + d.y : '');
    return '<a class="card" href="' + up + 'trial/' + esc(d.n) + '.html"><span class="pill ' + L[1] + '">' + esc(L[0]) + '</span>' +
      '<h3>' + esc(d.h) + '</h3><p>' + esc(d.w) + '</p><span class="meta">' + m + '</span></a>';
  }
  function suggest(ws){
    var qs = meta.q || [], hit = qs.filter(function(x){ return ws.some(function(w){ return x.say.some(function(s){ return s.indexOf(w) === 0 || w.indexOf(s) === 0; }) || x.title.toLowerCase().indexOf(w) >= 0; }); });
    if (!hit.length) hit = qs.slice(0, 6);
    return '<p class="body" style="font-size:16px">No trials match every word. Try fewer words, clear a filter, or try one of these topics:</p><div class="chips" style="margin-top:12px">' +
      hit.map(function(x){ return '<a class="chip" href="' + up + 'q/' + x.slug + '.html">' + esc(x.title) + '</a>'; }).join('') + '</div>';
  }
  function render(){
    var raw = q.value.trim(), ws = words(raw);
    if (!full && !ws.length && !filtering()) { list.innerHTML = ''; count.textContent = ''; more.hidden = true; dym.innerHTML = ''; root.classList.remove('on'); return; }
    root.classList.add('on');
    var hits = data.filter(function(d){ return match(d, ws); });
    count.textContent = raw && ws.length ? hits.length.toLocaleString() + (hits.length === 1 ? ' trial matches' : ' trials match') + ' “' + raw + '”' : hits.length.toLocaleString() + (hits.length === 1 ? ' trial' : ' trials');
    list.innerHTML = hits.slice(0, shown).map(card).join('');
    dym.innerHTML = hits.length ? '' : suggest(ws);
    more.hidden = hits.length <= shown;
    if (!full) { more.textContent = 'See all ' + hits.length.toLocaleString(); }
  }
  function track(){ if (window.ttTrack) window.ttTrack.search(q.value, data.filter(function(d){ return match(d, words(q.value.trim())); }).length, {evidence: state.l, topic: state.t, kind: state.c, size: state.s, finished: state.y}); }
  function remember(){ try { sessionStorage.setItem('tt-q', q.value); sessionStorage.setItem('tt-f', JSON.stringify(state)); } catch (e) {} }
  function press(){
    ['l','s','y'].forEach(function(k){ document.querySelectorAll('[data-' + k + ']').forEach(function(b){ b.setAttribute('aria-pressed', b.getAttribute('data-' + k) === state[k]); }); });
  }
  root.querySelectorAll('[data-l],[data-s],[data-y]').forEach(function(b){
    b.addEventListener('click', function(){ ['l','s','y'].forEach(function(k){ if (b.hasAttribute('data-' + k)) state[k] = b.getAttribute('data-' + k); }); shown = step; press(); remember(); render(); track(); });
  });
  var tsel = document.getElementById('topic'), csel = document.getElementById('kind');
  if (tsel) tsel.addEventListener('change', function(){ state.t = tsel.value; shown = step; remember(); render(); track(); });
  if (csel) csel.addEventListener('change', function(){ state.c = csel.value; shown = step; remember(); render(); track(); });
  document.getElementById('f').addEventListener('submit', function(e){ e.preventDefault(); remember(); if (!full && (q.value.trim() || filtering())) location.href = up + 'explore.html'; });
  more.addEventListener('click', function(){ if (!full) { remember(); location.href = up + 'explore.html'; return; } shown += 30; render(); });
  root.querySelectorAll('[data-ask]').forEach(function(b){ b.addEventListener('click', function(){ q.value = b.dataset.ask; render(); track(); q.focus(); }); });
  list.addEventListener('click', function(e){ var a = e.target.closest('a.card'); if (a && window.ttTrack) window.ttTrack.click(q.value, (a.getAttribute('href') || '').replace(/^.*trial\//, '').replace('.html', '')); });
  if (full) { try { var saved = sessionStorage.getItem('tt-q'), f = JSON.parse(sessionStorage.getItem('tt-f') || 'null'); if (saved) q.value = saved;
    if (f) { Object.keys(state).forEach(function(k){ state[k] = f[k] || ''; }); if (tsel) tsel.value = state.t; if (csel) csel.value = state.c; } } catch (e) {} }
  fetch(up + 'assets/index.json?v=' + (root.dataset.v || '')).then(function(r){ return r.json(); }).then(function(j){
    data = j.cards; meta = j.meta; LABEL = meta.labels || {}; press();
    q.addEventListener('input', function(){ shown = step; remember(); render(); track(); });
    render();
  }).catch(function(){ count.textContent = 'Search could not load. Browse the topics instead.'; if (window.ttTrack) window.ttTrack.error('search index did not load'); });
})();
"""

# Private visit counting (see ../analytics). The page only loads the tracker when
# analytics-endpoint.txt holds the collector's address; with no file, nothing is sent.
TRACK_JS = r"""(function(){
  // Private, cookieless visit counting. No IP addresses or cookies are stored.
  // A random ID lives in sessionStorage and disappears when the tab closes.
  // Searches and filters are sent without that ID, so they can't be tied to a visitor.
  var m = document.querySelector('meta[name="tt-endpoint"]'), url = m && m.content;
  if (!url) return;
  var h = location.hostname, local = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(h);
  var ls = function(k, v){ try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } };
  var ss = function(k, v){ try { if (v === undefined) return sessionStorage.getItem(k); sessionStorage.setItem(k, v); } catch (e) { return null; } };
  if (local) {
    // On a local preview, add ?test=on to the address to record your visits as tests, ?test=off to stop.
    var tm = /[?&]test=(on|off)\b/.exec(location.search);
    if (tm) { try { if (tm[1] === 'on') localStorage.setItem('tt-test', '1'); else localStorage.removeItem('tt-test'); } catch (e) {} }
    if (ls('tt-test')) document.addEventListener('DOMContentLoaded', function(){
      var b = document.createElement('a');
      b.href = location.pathname + '?test=off'; b.textContent = 'Test mode: visits recorded · turn off';
      b.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:99;background:#FFF6DA;color:#141821;border:1px solid #E5D39A;border-radius:999px;padding:7px 14px;font:500 13px Inter,sans-serif;text-decoration:none;box-shadow:0 4px 14px rgba(0,0,0,.12)';
      document.body.appendChild(b);
    });
  }
  if (local && !ls('tt-test')) return;                       // local previews never count
  if (navigator.globalPrivacyControl === true) return;       // honour Global Privacy Control
  var ua = navigator.userAgent || '';
  if (navigator.webdriver || /bot|crawl|spider|slurp|headless|lighthouse|preview|facebookexternalhit/i.test(ua)) return;

  var q = [], pad = function(n){ return (n < 10 ? '0' : '') + n; }, d = new Date();
  var today = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()), month = today.slice(0, 7);
  var seen = (ls('tt-v') || '|').split('|');                 // only dates are stored, never an ID
  var newDay = seen[0] !== today ? 1 : 0, newMonth = seen[1] !== month ? 1 : 0;
  ls('tt-v', today + '|' + month);
  var sid = ss('tt-s'); if (!sid) { sid = (local ? 'test-' : '') + Math.random().toString(36).slice(2, 10); ss('tt-s', sid); }
  var idx = +(ss('tt-n') || 0) + 1; ss('tt-n', idx);
  var path = location.pathname.replace(/\/index\.html$/, '/'), meta = document.querySelector('meta[name="tt-page"]');
  var kind = meta ? meta.content : path === '/' ? 'home' : /explore/.test(path) ? 'search' : /^\/q\//.test(path) ? 'topic' : /^\/trial\//.test(path) ? 'trial' : /method/.test(path) ? 'method' : 'other';
  var w = innerWidth, device = w < 700 ? 'mobile' : w < 1100 ? 'tablet' : 'desktop';
  var browser = /Edg\//.test(ua) ? 'Edge' : /OPR\//.test(ua) ? 'Opera' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : 'Other';
  var os = /iPhone|iPad|iPod/.test(ua) ? 'iOS' : /Android/.test(ua) ? 'Android' : /Mac OS X/.test(ua) ? 'Mac' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : 'Other';
  var ref = ''; try { var r = new URL(document.referrer); if (r.hostname !== h) ref = r.hostname.replace(/^www\./, ''); } catch (e) {}
  var utm = (location.search.match(/[?&]utm_source=([^&]{1,40})/) || [])[1] || '';
  var tz = ''; try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) {}
  var base = {sid: sid, path: path, kind: kind, i: idx};

  function send(now){
    if (!q.length) return;
    var body = JSON.stringify({v: 1, e: q.splice(0, 40)});
    var ok = false;
    try { ok = navigator.sendBeacon && navigator.sendBeacon(url, new Blob([body], {type: 'text/plain'})); } catch (e) {}
    if (!ok) { try { fetch(url, {method: 'POST', body: body, keepalive: true, mode: 'no-cors', headers: {'Content-Type': 'text/plain'}}); } catch (e) {} }
    if (q.length) send(now);
  }
  function push(o, now){ o.t = Date.now(); q.push(o); if (now || q.length >= 20) send(); }
  function ev(type, extra, now){ var o = {tab: 'events', type: type}; for (var k in base) o[k] = base[k]; for (var x in extra) o[x] = extra[x]; push(o, now); }

  // The page view goes out at once; everything else is batched until the page is hidden.
  ev('pageview', {nd: newDay, nm: newMonth, ref: ref, utm: utm, device: device, sw: w, browser: browser, os: os,
                  lang: (navigator.language || '').slice(0, 5), tz: tz}, true);
  if (kind === '404') push({tab: 'errors', kind: local ? 'test-404' : '404', path: path, msg: ref ? 'from ' + ref : '', src: '', line: 0}, true);

  var start = Date.now(), maxScroll = 0, hidden = false;
  addEventListener('scroll', function(){
    var s = (scrollY + innerHeight) / Math.max(1, document.documentElement.scrollHeight);
    if (s > maxScroll) maxScroll = s;
  }, {passive: true});
  addEventListener('load', function(){
    setTimeout(function(){
      var n = performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
      if (n && n.loadEventEnd > 0) ev('perf', {val: Math.round(n.loadEventEnd)});
    }, 0);
  });
  function leave(){
    if (hidden) return; hidden = true;
    if (typeof flushSearch === 'function') flushSearch();
    ev('leave', {val: Math.round((Date.now() - start) / 1000), scroll: Math.round(Math.min(1, maxScroll) * 100)});
    send();
  }
  document.addEventListener('visibilitychange', function(){ if (document.visibilityState === 'hidden') leave(); else { hidden = false; start = Date.now(); } });
  addEventListener('pagehide', leave);

  // Clicks out to sources, and data downloads
  document.addEventListener('click', function(e){
    var a = e.target.closest && e.target.closest('a[href]'); if (!a) return;
    var href = a.getAttribute('href') || '';
    if (/data\/trials\.(csv|json)$/.test(href)) ev('download', {detail: href.split('/').pop()});
    else if (/^https?:/.test(href) && a.hostname !== h) ev('outbound', {detail: a.hostname.replace(/^www\./, '')});
  }, true);

  // Errors
  var errs = 0;
  function err(kind, msg, src, line){
    if (++errs > 5) return;
    push({tab: 'errors', kind: (local ? 'test-' : '') + kind, path: path, msg: String(msg || '').slice(0, 200), src: String(src || '').replace(location.origin, '').slice(0, 120), line: line || 0}, true);
  }
  addEventListener('error', function(e){
    if (e.target && e.target !== window && (e.target.src || e.target.href)) err('resource', 'failed to load', e.target.src || e.target.href, 0);
    else err('js', e.message, e.filename, e.lineno);
  }, true);
  addEventListener('unhandledrejection', function(e){ err('js', e.reason && (e.reason.message || e.reason), '', 0); });

  // Search and filters: recorded without the session ID, once the visitor pauses.
  var timer = 0, last = '', pending = null;
  function flushSearch(){ if (pending) { clearTimeout(timer); var f = pending; pending = null; f(); } }
  function where(){ if (local) return 'local test'; return kind === 'search' ? 'search page' : kind === 'home' ? 'home' : kind; }
  window.ttTrack = {
    search: function(text, results, filters){
      text = String(text || '').toLowerCase().replace(/\s+/g, ' ').trim().slice(0, 100);
      var f = []; for (var k in filters || {}) if (filters[k]) f.push(k + '=' + filters[k]);
      var key = text + '|' + f.join(',');
      if ((!text && !f.length) || key === last) return;
      clearTimeout(timer);
      pending = function(){ last = key; push({tab: 'searches', kind: text ? 'search' : 'filter', q: text, n: results, f: f.join(' '), where: where(), nct: ''}); };
      timer = setTimeout(flushSearch, 1500);
    },
    click: function(text, nct){
      flushSearch();
      text = String(text || '').toLowerCase().replace(/\s+/g, ' ').trim().slice(0, 100);
      push({tab: 'searches', kind: 'click', q: text, n: '', f: '', where: where(), nct: nct}, true);
    },
    error: function(msg){ err('load', msg, '', 0); }
  };
})();
"""
ENDPOINT_FILE = ROOT / "analytics-endpoint.txt"


def endpoint() -> str:
    return ENDPOINT_FILE.read_text().strip() if ENDPOINT_FILE.exists() else ""


ASSET_V = hashlib.sha256((CSS + SITE_JS + SEARCH_JS + TRACK_JS).encode()).hexdigest()[:8]
INDEX_V = ""  # set by build() from the search index's content, so a new index is never served stale


def e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def label_code(label: str) -> str:
    return LABELS[label][0]


def pill(label: str) -> str:
    return f'<span class="pill {LABELS[label][1]}">{e(label)}</span>'


def nice_cond(c: dict) -> str:
    """Registry MeSH names read 'Diabetes Mellitus, Type 2'; show them as written."""
    return c["condition"]


def layout(title: str, body: str, depth: int, current: str = "", desc: str = "", kind: str = "") -> str:
    up = "/" if depth < 0 else "../" * depth
    ep = endpoint()
    track = (f'<meta name="tt-endpoint" content="{e(ep)}">\n' + (f'<meta name="tt-page" content="{e(kind)}">\n' if kind else "")
             + f'<script src="{up}assets/track.js?v={ASSET_V}" defer></script>\n') if ep else ""
    nav = [("explore.html", "Search all trials", "explore"), ("index.html#topics", "Topics", "topics"), ("method.html", "How it works", "method")]
    links = "".join(f'<a class="nav" href="{up}{h}"{" aria-current=\"page\"" if k == current else ""}>{t}</a>' for h, t, k in nav)
    d = desc or f"{TAGLINE}. Real human trials of unexpected treatments, ranked by how surprising they are, with what was found."
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(d)}">
<meta property="og:site_name" content="{e(NAME)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(d)}">
<meta property="og:type" content="website">
<meta property="og:image" content="{SITE_URL}/assets/og.png?v={OG_V}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(NAME)}: surprising treatments, tested on people">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(d)}">
<meta name="twitter:image" content="{SITE_URL}/assets/og.png?v={OG_V}">
<link rel="icon" href="{up}assets/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@500;600;700&amp;family=Inter:wght@400;500;600&amp;display=swap" rel="stylesheet">
<link rel="stylesheet" href="{up}assets/style.css?v={ASSET_V}">
<meta name="theme-color" content="#C9D4E0">
<script src="{up}assets/site.js?v={ASSET_V}" defer></script>
{track}</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<div class="page">
<header class="top"><div class="wide">
<a class="brand" href="{up}index.html"><i aria-hidden="true"></i>{e(NAME)}</a>
<nav aria-label="Main" class="mainnav">{links}</nav>
</div></header>
<div class="notice" role="note"><div class="wide"><b>Not medical advice.</b><span>{e(DISCLAIMER)}</span></div></div>
<main id="main">
{body}
</main>
<footer class="site"><div class="wide">
<div style="max-width:560px;display:flex;flex-direction:column;gap:10px">
<span class="brand" style="font-size:18px"><i aria-hidden="true"></i>{e(NAME)}</span>
<p class="small" style="margin:0;color:var(--ink2)">{e(TAGLINE)}.</p>
<p class="small" style="margin:0;color:var(--ink3)">{e(DISCLAIMER)} This site is not for choosing a treatment. For trusted health information, see <a href="https://medlineplus.gov/">MedlinePlus</a>.</p>
</div>
<nav aria-label="Footer" style="display:flex;flex-wrap:wrap;gap:20px;font-size:14px">
<a href="{up}method.html">How it works</a>
<a href="{up}method.html#report">Report a problem</a>
<a href="{up}data/trials.csv">Download the data</a>
</nav>
</div></footer>
</div>
</body>
</html>
"""


def card_html(c: dict, up: str = "") -> str:
    f = c["facts"]
    if is_up(c):
        end = (f.get("expected_end") or "")[:4]
        meta = f'{e(nice_cond(c))} · {f["participants"]:,} people{" planned" if f.get("planned") else ""}' + (f' · results expected {e(end)}' if end else "")
    else:
        meta = f'{e(nice_cond(c))} · {f["participants"]:,} people' + (f' · {e(f["year"])}' if f["year"] else "")
    return (f'<a class="card" href="{up}trial/{e(c["nct"])}.html">{pill(c["label"])}'
            f'<h3>{e(c["headline"])}</h3><p>{e(c["why_surprising"])}</p><span class="meta">{meta}</span></a>')


def _rx(terms: list[str]) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(re.escape(t) for t in terms) + r")", re.I)


def topic_text(c: dict) -> str:
    # The condition, who took part, and the part of the headline after "tested"
    # say what a trial was for. The start of the headline is left out: it names
    # the drug's usual use ("An acne antibiotic tested for stroke"), which would
    # file the card under acne.
    head = re.split(r"\btested\b", c["headline"], maxsplit=1)
    aim = head[1] if len(head) == 2 else c["headline"]
    text = " ".join([c["condition"], c["condition_category"], c["who"], aim])
    return re.sub(r"heartburn", "acid reflux", text, flags=re.I)


def assign_topics(cards: list[dict]) -> dict[str, list[dict]]:
    out = {}
    for slug, _t, terms, _say in QUESTIONS:
        rx = _rx(terms)
        out[slug] = [c for c in cards if rx.search(topic_text(c))]
    return out


def considered(sheets: list[dict]) -> dict[str, int]:
    """How many shortlisted trials each question looked at (read, whether carded or not)."""
    out = {}
    for slug, _t, terms, _say in QUESTIONS:
        rx = _rx(terms)
        out[slug] = sum(1 for s in sheets if rx.search(" ".join([s["pair"]["condition"], s["pair"]["condition_category"], *s["conditions"], s["title"]])))
    return out


def question_title(t: str) -> str:
    """A topic's short display name: "the heart and circulation" -> "Heart and circulation"."""
    t = re.sub(r"^the ", "", t)
    return t[0].upper() + t[1:]


def finder_parts(up: str, full: bool, kinds: list[str], topics: list[tuple[str, str]], filters: bool) -> tuple[str, str, str, str]:
    """The search box, the filter panel, the results area and the root's data attributes.
    The home page places them apart (box in the hero, filters below it); explore stacks them."""
    asks = ["memory", "can't sleep", "heart", "pain", "drinking", "skin"]
    chips = "".join(f'<button type="button" class="chip" data-ask="{e(a)}">{e(a)}</button>' for a in asks)
    filt = ""
    if filters:
        lab = ('<button type="button" class="chip" data-l="">Any</button>'
               + "".join(f'<button type="button" class="chip" data-l="{v[0]}">{e(k)}</button>' for k, v in LABELS.items()))
        size = ('<button type="button" class="chip" data-s="">Any</button><button type="button" class="chip" data-s="s">Under 50</button>'
                '<button type="button" class="chip" data-s="m">50 to 199</button><button type="button" class="chip" data-s="l">200 or more</button>')
        year = ('<button type="button" class="chip" data-y="">Any</button><button type="button" class="chip" data-y="a">Before 2010</button>'
                '<button type="button" class="chip" data-y="b">2010 to 2019</button><button type="button" class="chip" data-y="c">2020 on</button>')
        tops = '<option value="">All topics</option>' + "".join(f'<option value="{s}">{e(question_title(t))}</option>' for s, t in topics)
        ks = '<option value="">All kinds</option>' + "".join(f'<option value="{e(k)}">{e(k)}</option>' for k in kinds)
        filt = f"""<div class="filters">
<div class="row"><span class="lab">Evidence</span><div class="chips">{lab}</div></div>
<div class="row"><span class="lab">Topic</span><label class="sr" for="topic">Topic</label><select class="sel" id="topic">{tops}</select>
<label class="sr" for="kind">Kind of treatment</label><select class="sel" id="kind">{ks}</select></div>
<div class="row"><span class="lab">Trial size</span><div class="chips">{size}</div></div>
<div class="row"><span class="lab">Finished</span><div class="chips">{year}</div></div>
</div>"""
    btn = "Show more" if full else "See all"
    attrs = f'id="finder" data-up="{up}" data-full="{1 if full else 0}" data-v="{INDEX_V}"'
    form = f"""<form id="f" class="search" role="search"><label class="sr" for="q">Ask what's been tried for…</label>
<input id="q" type="search" autocomplete="off" placeholder="Ask what's been tried for…" enterkeyhint="search">
<button class="btn btn-dark" type="submit">Search</button></form>
<div class="chips" aria-label="Example searches"><span class="small" style="align-self:center">Try:</span>{chips}</div>"""
    results = f"""<div class="results" aria-live="polite"><span class="count" id="count"></span><div class="grid" id="list"></div><div id="dym"></div>
<button type="button" class="btn btn-line" id="more" hidden style="align-self:flex-start">{btn}</button></div>
<script src="{up}assets/search.js?v={ASSET_V}" defer></script>"""
    return form, filt, results, attrs


def finder(up: str, full: bool, kinds: list[str], topics: list[tuple[str, str]]) -> str:
    form, filt, results, attrs = finder_parts(up, full, kinds, topics, full)
    return f'<div {attrs} style="display:flex;flex-direction:column;gap:18px">{form}{filt}{results}</div>'


def home(cards, qs, counts, report, topics, kinds) -> str:
    done = [c for c in cards if not is_up(c)]
    top = done[:4]
    fl = "".join(
        f'<div class="fwrap" data-speed="{s}"><a class="fcard" href="trial/{e(c["nct"])}.html">'
        f'<span class="yr">{e(c["intervention_category"])}</span><strong>{e(c["headline"])}</strong>'
        f'<span>{e(c["why_surprising"])}</span></a></div>'
        for c, s in zip(top, ("-0.06", "0.05", "-0.03", "0.07")))
    rest = done[4:22]
    cols = [rest[i::3] for i in range(3)]
    pcols = "".join(f'<div class="pcol" data-speed="{s}">' + "".join(card_html(c) for c in col) + "</div>"
                    for col, s in zip(cols, ("-0.03", "0.02", "-0.05")))
    tiles = "".join(f'<a class="qtile" href="q/{s}.html"><strong>{e(question_title(t))}</strong><span>{len(qs[s])} trials</span></a>'
                    for s, t, _a, _b in QUESTIONS if s in qs)
    lab = report["labels"]
    read = report["written"] + sum(report["skipped"].values())
    bento = f"""<div class="bento">
<div class="w2 hl"><span class="kicker">Trials we picked</span><p>Each one is a real, registered human trial of a treatment you might not expect for that condition.</p><span class="n">{len(cards)}</span></div>
<div><span class="kicker">Effect reported</span><p>{e(LABELS["Single study, effect reported"][2])}</p><span class="n">{lab.get("Single study, effect reported", 0)}</span></div>
<div><span class="kicker">No effect found</span><p>{e(LABELS["Single study, no effect found"][2])}</p><span class="n">{lab.get("Single study, no effect found", 0)}</span></div>
<div class="w2 soft"><span class="kicker">Unclear</span><p>{e(LABELS["Unclear"][2])} Most trials end here, and we say so rather than guess.</p><span class="n">{lab.get("Unclear", 0)}</span></div>
<a class="w2" href="method.html"><span class="kicker">Trials we read to find them</span><p>Most surprising-looking trials turned out to be ordinary once we read them, so we left them out. See how we choose.</p><span class="n">{read:,}</span></a>
</div>"""
    form, filt, results, attrs = finder_parts("", False, kinds, topics, True)
    body = f"""
<section class="hero" {attrs}><div class="wide hero-grid">
<div class="hero-copy">
<h1 class="hero-h">Surprising treatments, <span class="ac">tested on people</span></h1>
<p class="lede">Old drugs tried for new diseases, everyday things tested as treatments. Search {len(cards)} real clinical trials, ranked by how unexpected the idea is, and see what each one found.</p>
{form}
</div>
<div class="float-stack" aria-label="Four of the most surprising trials">{fl}</div>
</div>
<div class="wide home-filters">{filt}{results}</div></section>

<section class="band reveal"><div class="wide">
<div class="sechead"><div><h2 class="h-xl">Most unexpected</h2></div>
<a class="btn btn-line" href="explore.html">Search all {len(cards)} trials</a></div>
<div class="pcols">{pcols}</div>
</div></section>

<section class="band reveal" id="topics"><div class="wide">
<div class="sechead"><div><h2 class="h-xl">Browse by topic</h2>
<p class="body">Each topic lists every trial we picked, most surprising first. We add a topic once it has at least {MIN_QUESTION} trials.</p></div></div>
<div class="qgrid">{tiles}</div>
</div></section>

<section class="band reveal"><div class="wide">
<div class="sechead"><div><h2 class="h-xl">What each label means</h2>
<p class="body">The label is set by code from the trial's posted results, never written by hand. One study is never the last word.</p></div></div>
{bento}
</div></section>

<section class="band reveal"><div class="wide"><div class="cta">
<div><h2>Search every trial</h2><p>Filter every trial we picked by evidence, topic, kind of treatment, trial size and year.</p></div>
<a class="btn" href="explore.html">Search all trials</a>
</div></div></section>
"""
    return layout(f"{NAME} · {TAGLINE}", body, 0)


def explore(cards, topics, kinds) -> str:
    body = f"""<section class="hero" style="padding-bottom:0"><div class="wide" style="display:flex;flex-direction:column;gap:22px">
<h1 class="h-xl">All <span class="ac">{len(cards)} trials</span></h1>
<p class="lede">Type a condition, a treatment or an everyday word. Results are ranked by how unusual the pairing is.</p>
{finder("", True, kinds, topics)}
<noscript><p class="body">Search needs JavaScript. You can still browse every trial through the <a href="index.html#topics">topic pages</a>.</p></noscript>
</div></section>"""
    return layout(f"Search all trials · {NAME}", body, 0, "explore")


def question_page(slug, title, cards, n_considered) -> str:
    done = [c for c in cards if not is_up(c)]
    up = [c for c in cards if is_up(c)]
    items = "".join(card_html(c, "../") for c in done)
    lab = {k: sum(1 for c in cards if c["label"] == k) for k in LABELS}
    up_html = ""
    if up:
        up_html = f"""<section class="band" style="padding-top:8px"><div class="wide">
<div class="sechead"><div><h2 class="h-l">Still running</h2>
<p class="body">These trials are still running, so there are no results yet. For each one we show what is being tested and when results are expected. We'll update them when results are posted.</p></div></div>
<div class="grid">{"".join(card_html(c, "../") for c in up)}</div></div></section>"""
    body = f"""<section class="hero" style="padding-bottom:0"><div class="wide" style="display:flex;flex-direction:column;gap:20px">
<h1 class="h-xl"><span class="ac">{e(question_title(title))}</span></h1>
<p class="lede">{len(done)} finished trials of treatments you might not expect for {e(title)}, most surprising first{f", and {len(up)} still being tested" if up else ""}. We read {n_considered:,} unusual-looking trials on this topic to find them.</p>
<p class="small num">{lab["Single study, effect reported"]} reported an effect · {lab["Single study, no effect found"]} found no clear effect · {lab["Unclear"]} unclear{f" · {len(up)} still being tested" if up else ""}</p>
</div></section>
<section class="band" style="padding-top:40px"><div class="wide"><div class="grid">{items}</div></div></section>
{up_html}"""
    return layout(f"{question_title(title)} · {NAME}", body, 1, desc=f"Unexpected treatments tested in real human trials for {title}, with what each found.")


def _fmt(v: float) -> str:
    if v == int(v) and abs(v) < 1e9:
        return f"{int(v):,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def results_block(c) -> str:
    """The main measure's posted numbers per group, the p-value in words, and safety."""
    reg = c.get("registry") or {}
    pr = reg.get("primary")
    out = []
    if pr:
        rows = pr["rows"]
        vals = [r["value"] for r in rows]
        if pr["count"]:
            widths = [(r["value"] / r["n"] * 100) if r.get("n") else None for r in rows]
        elif min(vals) >= 0 and max(vals) > 0:
            widths = [v / max(vals) * 100 for v in vals]
        else:
            widths = [None] * len(rows)
        bars = []
        for r, w in zip(rows, widths):
            if pr["count"] and r.get("n"):
                val = f"{_fmt(r['value'])} of {_fmt(r['n'])}"
            elif r.get("n"):
                val = f"{_fmt(r['value'])} ({_fmt(r['n'])} people)"
            else:
                val = _fmt(r["value"])
            if w is None:
                bars.append(f'<div class="rbar nobar"><span>{e(r["group"])}</span><span class="v">{e(val)}</span></div>')
            else:
                bars.append(f'<div class="rbar"><span>{e(r["group"])}</span><div class="t"><div style="width:{max(0, min(100, w)):.1f}%"></div></div><span class="v">{e(val)}</span></div>')
        unit = pr["unit"]
        if pr["param"] and len(unit) > 1 and unit[0].isupper() and unit[1].islower():
            unit = unit[0].lower() + unit[1:]
        shown = "people with this outcome" if pr["count"] else " ".join(x for x in (pr["param"], unit) if x)
        notes = []
        if pr["parts"] > 1:
            notes.append(f"The registry splits this measure into {pr['parts']} parts (time points or categories). Shown here: {pr['part'] or 'the first part'}.")
        if not pr["count"]:
            notes.append("Bars are scaled to the largest value. A higher number isn't always better: check what the measure counts." if widths[0] is not None else "Some values are below zero, so no bars are drawn.")
        out.append(f"""<div class="box res">
<span class="kicker">The numbers</span>
<h3>{e(pr["measure"])}</h3>
<p class="small" style="margin:0">Shown as: {e(shown or "the registry's posted value")}. Time frame: {e(pr["time_frame"] or "not stated")}.</p>
<div>{"".join(bars)}</div>
{f'<p style="margin:0;font-size:16px;line-height:1.6;color:var(--ink2)">{e(pr["p"])}</p>' if pr["p"] else '<p class="small" style="margin:0">No statistical test comparing the groups was posted.</p>'}
{"".join(f'<p class="small" style="margin:0">{e(n)}</p>' for n in notes)}
<p class="small" style="margin:0">Numbers as posted to the registry. They describe this one trial, not what would happen to you.</p>
</div>""")
    sf = [r for r in reg.get("safety") or [] if r.get("at_risk") is not None or r.get("started") is not None]
    if sf:
        def cell(a, b):
            return f"{_fmt(a)} of {_fmt(b)}" if a is not None and b else "Not posted"
        rows = "".join(f'<tr><td>{e(r["group"])}</td><td class="n">{cell(r.get("finished"), r.get("started"))}</td><td class="n">{cell(r.get("serious"), r.get("at_risk"))}</td></tr>' for r in sf)
        out.append(f"""<div class="box res">
<span class="kicker">Dropouts and safety</span>
<table class="rtab"><thead><tr><th>Group</th><th>Finished the trial</th><th>Serious side effects</th></tr></thead><tbody>{rows}</tbody></table>
<p class="small" style="margin:0">Serious side effects are serious medical events recorded during the trial, such as a hospital stay, whether or not the treatment caused them.</p>
</div>""")
    return "".join(out)


def researchers_words(c) -> str:
    """The registry's own summary, shown under the question as a quieter quote."""
    summ = (c.get("registry") or {}).get("summary")
    if not summ:
        return ""
    return f"""<div class="rwords"><span class="kicker">In the researchers' words</span>
<blockquote class="quote">{e(summ)}</blockquote>
<p class="small" style="margin:0">From the trial's summary on ClinicalTrials.gov, shortened, with doses removed. <a href="{e(c["links"]["registry"])}">Read the full description</a>.</p>
</div>"""


def trial_page(c, related) -> str:
    f = c["facts"]
    up = is_up(c)
    end_year = (f.get("expected_end") or "")[:4]
    upnote = ""
    if up:
        started = f.get("start") or ""
        upnote = f"""<div class="upnote"><span class="kicker">When results come in</span>
<p style="margin:0">{"It started in " + e(started[:4]) + ". " if started and started[:7] <= c["snapshot"][:7] else ("It is due to start in " + e(started[:4]) + ". " if started else "")}When results are posted to the registry, we'll update this page with what the trial found.</p>
<p class="small" style="margin:0">Status as listed in the {e(c["snapshot"])} copy of the registry. Planned numbers and dates often change. <a href="{e(c["links"]["registry"])}">Check the current record</a>.</p>
</div>"""
    mask = {"NONE": "None (open label)", "SINGLE": "Single blind", "DOUBLE": "Double blind", "TRIPLE": "Triple blind", "QUADRUPLE": "Quadruple blind"}.get(f["masking"] or "", f["masking"] or "Not stated")
    phase = (f["phase"] or "n/a").replace("PHASE", "Phase ").replace("EARLY_", "Early ").replace("/", " / ")
    if phase == "NA" or phase == "n/a":
        phase = "Not given"
    pm = c["links"].get("pubmed") or []
    papers = "".join(f'<li><a href="https://pubmed.ncbi.nlm.nih.gov/{e(p)}/">PubMed {e(p)}</a></li>' for p in pm) or "<li>No linked paper in the registry.</li>"
    rel = "".join(card_html(r, "../") for r in related)
    rel_html = f'<section class="band"><div class="wide"><div class="sechead"><div><h2 class="h-l">Related trials</h2></div></div><div class="grid">{rel}</div></div></section>' if rel else ""
    body = f"""<div class="wrap">
<div class="trial-head">
<h1 class="h-xl">{e(c["headline"])}</h1>
<div>{pill(c["label"])}</div>
<div class="why-s"><span class="kicker">Why it's surprising</span><p>{e(c["why_surprising"])}</p></div>
{f'<div class="qbox"><span class="kicker">The question</span><p>{e(c["question"])}</p></div>' if c.get("question") else ""}
{researchers_words(c)}
</div>
<dl class="fields">
<div><dt>The idea</dt><dd>{e(c["why"])}</dd></div>
<div><dt>{"Who is taking part" if up else "Who took part"}</dt><dd>{e(c["who"])}</dd></div>
<div><dt>{"What they are doing" if up else "What they did"}</dt><dd>{e(c["how"])}</dd></div>
<div><dt>{"What they will measure" if up else "What they measured"}</dt><dd>{e(c["measured"][0].upper() + c["measured"][1:])}.</dd></div>
<div><dt>{"Results" if up else "What they found"}</dt><dd><strong style="color:var(--ink)">{e(c["found"])}</strong>{f'<span class="direction">{e(c["direction"])}</span>' if c.get("direction") else ""}<span class="small" style="display:block;margin-top:6px">{e(LABELS[c["label"]][2])}</span></dd></div>
</dl>
{results_block(c) if not up else upnote}
<div class="facts">
<div><span class="v">{f["participants"]:,}</span><span class="k">{"people planned" if f.get("planned") else "people"}</span></div>
<div><span class="v">{"Yes" if f["randomized"] else "No"}</span><span class="k">randomised</span></div>
<div><span class="v" style="font-size:17px">{e(mask)}</span><span class="k">blinding</span></div>
<div><span class="v" style="font-size:17px">{e(phase)}</span><span class="k">phase</span></div>
{f'<div><span class="v">{e(end_year or "n/a")}</span><span class="k">results expected</span></div>' if up else f'<div><span class="v">{e(f["year"] or "n/a")}</span><span class="k">finished</span></div>'}
</div>
<div class="box" style="margin-top:28px;display:grid;gap:10px">
<span class="kicker">Sources</span>
<ul style="margin:0;padding-left:20px;line-height:1.8"><li><a href="{e(c["links"]["registry"])}">Trial record on ClinicalTrials.gov ({e(c["nct"])})</a></li>{papers}</ul>
<p class="small" style="margin:0">Tested: {e(", ".join(c["tested"]))}. Registry terms: {e(c["intervention"])} ({e(c["intervention_category"].lower())}) for {e(c["condition"])}.
Scored in the {e(c["snapshot"])} release. Plain-language summary drafted with AI and checked by our automated rules. <a href="../method.html">How we pick trials</a>.</p>
</div>
</div>
{rel_html}"""
    return layout(f"{c['headline']} · {NAME}", body, 1, desc=c["why_surprising"])


def not_found_page() -> str:
    body = """<div class="wrap"><div class="trial-head">
<h1 class="h-xl">Page not found</h1>
<p class="body">That page doesn't exist, or it has moved.</p>
<p class="body"><a href="/explore.html">Search all trials</a> or <a href="/index.html#topics">browse by topic</a>.</p>
</div></div>"""
    return layout(f"Page not found · {NAME}", body, -1, kind="404")


def removed_page(nct: str, reason: str, release: str) -> str:
    body = f"""<div class="wrap"><div class="trial-head">
<h1 class="h-xl">Trial removed</h1>
<p class="body">We took {e(nct)} off the site in the {e(release)} release. Reason: {e(reason)}.</p>
<p class="body"><a href="https://clinicaltrials.gov/study/{e(nct)}">The trial record is still on ClinicalTrials.gov.</a></p>
</div></div>"""
    return layout(f"Trial removed · {NAME}", body, 1, kind="removed")


def privacy_html() -> str:
    if not endpoint():
        return """<h2 id="privacy">Privacy</h2>
<p>We don't use cookies, and we don't track your visit.</p>"""
    return """<h2 id="privacy">Privacy</h2>
<p>We count visits so we can see which pages are useful and what people look for. We don't use cookies and we never store IP addresses. While a tab is open it carries a random number, so we can tell how many pages one visit included; it disappears when you close the tab. Your browser also remembers the date of your last visit, so we can count daily visitors without an ID.</p>
<p>We record the words typed into search and the filters chosen, but never with that random number or anything else that could link them to you. If your browser sends Global Privacy Control, nothing is recorded at all.</p>"""


def method(cards, report, qs, counts) -> str:
    sk = report["skipped"]
    read = report["written"] + sum(sk.values())
    names = {"not_surprising": "Not surprising once read", "mechanism_only": "A lab or drug-level study, no reader question",
             "duplicate_story": "Same idea as another trial we picked", "routine_care": "Routine or supportive care",
             "mislinked": "Registry tagged the wrong drug or condition", "population_only": "The condition was who enrolled, not what was tested",
             "unclear_what_tested": "Unclear what was tested", "sensitive_topic": "Touches a topic we leave out"}
    mx = max(sk.values()) if sk else 1
    bars = "".join(f'<div class="hbar"><span>{e(names.get(k, k))}</span><div class="t"><div style="width:{v / mx * 100:.1f}%"></div></div><span class="v">{v:,}</span></div>'
                   for k, v in sorted(sk.items(), key=lambda x: -x[1]))
    gates = [("G1", "Every trial we show is on our shortlist, with a stable ID."),
             ("G2", "Every number in the text appears in the trial record."),
             ("G3", "The text names the tested treatment and the condition, and uses no design words the trial didn't have (such as placebo or blinded)."),
             ("G4", "No banned words (cure, breakthrough, safe, works and others) and no doses."),
             ("G5", "The text doesn't contradict the evidence label: no result words on the written fields, and the finding sentence is set by code."),
             ("G6", "Length limits on every field."),
             ("G7", "Sensitive topics and trials that include children are left out before scoring."),
             ("G9", "On trials with a reported effect, the sentence saying which way it went must use only numbers from the record, with no banned words or doses.")]
    grows = "".join(f"<tr><td><strong>{g}</strong></td><td>{e(t)}</td></tr>" for g, t in gates)
    lrows = "".join(f'<tr><td>{pill(k)}</td><td>{e(v[2])}</td><td class="n">{report["labels"].get(k, 0)}</td></tr>' for k, v in LABELS.items())
    body = f"""<div class="wrap prose">
<div class="trial-head"><h1 class="h-xl">How we pick trials</h1>
<p class="lede">Everything here comes from public trial records. We score every trial in the registry for how unexpected it is, read the most surprising ones, and keep the ones that hold up. Labels and checks are applied by fixed rules, the same way every time.</p></div>

<h2>Sources</h2>
<p>Every trial comes from <a href="https://clinicaltrials.gov/">ClinicalTrials.gov</a>, the public registry of human studies. This release uses a copy of the registry taken on {e(cards[0]["snapshot"] if cards else "")}. Each trial page links to the trial record, and to the paper when the registry lists one.</p>

<h2>The surprise score</h2>
<p>The registry tags every trial with standard (MeSH) categories for its condition and its treatment. We count how often each kind of treatment has been tested for each kind of condition across the whole registry. A pairing that almost never happens, compared with how common each side is on its own, scores high. Each trial page shows the counts behind its score, for example “Of 2,664 trials on neurologic manifestations, only 3 tested antirheumatic agents.”</p>
<p>Before scoring, four filters drop pairings that only look odd because of how records are filled in, such as background drugs everyone in a trial gets. The shortlist also caps how many trials one pairing, one treatment or one condition can fill.</p>

<h2>Reading and picking</h2>
<p>We read {read:,} shortlisted trials. For each one, we either set it aside with a reason, or picked it and described it in plain words: the question the trial asked, the idea, who took part, what they did, what they measured, and a headline. We use AI to help draft these descriptions. The finding, the label, the numbers and the links come straight from the trial record.</p>
<p>Each trial page also shows facts that code copies straight from the trial record: the main measure's posted numbers for each group, the posted p-value in plain words, how many people finished in each group, how many had serious side effects, and, near the top, the first few sentences of the researchers' own summary, with doses removed. When the registry splits a measure into several time points, the page shows the one the posted test compared, or else the last one.</p>
<div class="box" style="margin:22px 0"><span class="kicker">Why we set aside {sum(sk.values()):,} of {read:,} trials</span>{bars}</div>

<h2>Evidence labels</h2>
<div class="scroll"><table class="tech"><thead><tr><th>Label</th><th>Rule</th><th class="n">Trials</th></tr></thead><tbody>{lrows}</tbody></table></div>
<p>A trial that posted results without a statistical test is <strong>Unclear</strong>, never “no effect”. A trial with several main measures is labelled on the first one listed. On trials labelled “effect reported”, one sentence says which way the difference went, using the posted numbers. Unclear trials say why they are unclear: no results posted, results posted without a test comparing the groups, a test without a usable p-value, or a trial designed only to show a treatment is no worse than another.</p>

<p><strong>Still being tested</strong> means the trial hasn't finished. They are scored on the same scale and pass the same checks, but the number of people is the planned number, and instead of a finding we give the trial's status and the date it expects its main results, as listed in the registry. They appear in their own section on each question page, never mixed in with finished trials.</p>

<h2>Checks</h2>
<div class="scroll"><table class="tech"><tbody>{grows}</tbody></table></div>
<p>In this release, {report["published"]} of the {report["written"]} trials we picked passed every check and are on the site. {len(report.get("failed", {}))} were held back.</p>

<h2>Limits</h2>
<ul><li>The plain-language descriptions are drafted with AI and checked by automated rules, not edited line by line, so a subtle wording error can get through.</li>
<li>The label uses posted results only. A trial whose results are only in a paper is Unclear.</li>
<li>A surprising pairing is not a promising one. Most of these ideas did not become treatments.</li>
<li>“What came next” (later papers citing a trial) is not shown yet.</li></ul>

<h2 id="report">Report a problem</h2>
<p>If something looks wrong, note the trial ID (it starts with NCT) and tell us what's wrong. We can take a trial off the site quickly, and its link then shows a short notice instead of breaking.</p>

{privacy_html()}
<h2>Data</h2>
<p>Every trial we picked is available as <a href="data/trials.csv">CSV</a> and <a href="data/trials.json">JSON</a>, with its surprise score and the counts behind it. Trial abstracts are never included.</p>
<p class="small">{e(DISCLAIMER)}</p>
</div>"""
    return layout(f"How it works · {NAME}", body, 0, "method")


def search_index(cards, topics_of, pages: set[str]) -> dict:
    syn = {}
    for slug, title, _terms, say in QUESTIONS:
        for w in say:
            syn.setdefault(w.lower().replace("'", ""), []).append(slug)
    out = []
    for c in cards:
        k = " ".join([c["headline"], c["why"], c["who"], c["how"], c["measured"], c.get("question", ""), c["condition"], c["condition_category"],
                      c["intervention"], c["intervention_category"], *c["tested"]]).lower()
        k = re.sub(r"[^a-z0-9\s-]", " ", k.replace("'", "").replace("’", ""))
        k = re.sub(r"\s+", " ", k).strip()
        out.append({"n": c["nct"], "h": c["headline"], "w": c["why_surprising"], "l": label_code(c["label"]),
                    "cn": c["condition"], "c": c["intervention_category"], "p": c["facts"]["participants"] or 0,
                    "y": int(c["facts"]["year"]) if c["facts"]["year"] else 0, "t": topics_of.get(c["nct"], []), "k": k,
                    **({"up": 1, "pl": 1 if c["facts"].get("planned") else 0, "ey": (c["facts"].get("expected_end") or "")[:4]} if is_up(c) else {})})
    qs = [{"slug": s, "title": question_title(t), "say": [w.lower().replace("'", "") for w in say]} for s, t, _x, say in QUESTIONS if s in pages]
    labels = {v[0]: [k, v[1]] for k, v in LABELS.items()}
    return {"meta": {"syn": syn, "alias": ALIAS, "stop": sorted(STOP), "q": qs, "labels": labels}, "cards": out}


def added(c: dict) -> str:
    """The date a trial was added, without the internal tool name."""
    m = re.search(r"\d{4}-\d{2}-\d{2}", c.get("written") or "")
    return m.group(0) if m else ""


def public(c: dict) -> dict:
    out = {k: v for k, v in c.items() if k != "written"}
    out["added"] = added(c)
    return out


def to_csv(cards) -> str:
    buf = io.StringIO()
    cols = ["nct", "headline", "label", "surprise", "why_surprising", "condition", "condition_category", "intervention",
            "intervention_category", "participants", "randomized", "masking", "phase", "year", "question", "why", "who", "how", "measured", "found", "direction", "registry", "snapshot", "added"]
    w = csv.writer(buf)
    w.writerow(cols)
    for c in cards:
        f = c["facts"]
        w.writerow([c["nct"], c["headline"], c["label"], c["surprise"], c["why_surprising"], c["condition"], c["condition_category"],
                    c["intervention"], c["intervention_category"], f["participants"], f["randomized"], f["masking"], f["phase"], f["year"],
                    c.get("question", ""), c["why"], c["who"], c["how"], c["measured"], c["found"], c.get("direction", ""), c["links"]["registry"], c["snapshot"], added(c)])
    return buf.getvalue()


def load_suppress(path: Path = SUPPRESS) -> dict[str, str]:
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                nct, _, reason = line.partition(" ")
                out[nct.upper()] = reason.strip() or "reported problem"
    return out


def visible_text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<head>.*?</head>", " ", page, flags=re.S | re.I)
    # Table cells and block elements end with a break, so "0 of 14" in one
    # cell and "G-FLIP" in the next never read as the dose "14 G".
    page = re.sub(r"</(td|th|tr|li|p|div|h[1-6])>", " \u2502 ", page, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", page))


def check_pages(pages: dict[str, str]) -> list[str]:
    """Build-time checks: G8 disclaimer on every page, and no doses in any page text."""
    problems = []
    for path, page in pages.items():
        if not path.endswith(".html"):
            continue
        if DISCLAIMER not in html.unescape(page):
            problems.append(f"{path}: disclaimer missing")
        txt = visible_text(page)
        m = DOSE.search(txt) or COUNT_DOSE.search(txt)
        if m:
            problems.append(f"{path}: dose-like text {m.group(0)!r}")
    return problems


def build(date: str, out: Path = SITE, suppress: dict[str, str] | None = None) -> dict:
    src = DATA / "cards" / date
    all_cards = json.loads((src / "cards.json").read_text())
    report = json.loads((src / "gate-report.json").read_text())
    suppress = load_suppress() if suppress is None else suppress
    cards = [c for c in all_cards if c["nct"] not in suppress]
    sheets_path = DATA / "shortlist" / date / "shortlist.jsonl"
    sheets = [json.loads(l) for l in sheets_path.read_text().splitlines()] if sheets_path.exists() else []

    by_topic = assign_topics(cards)
    qs = {s: v for s, v in by_topic.items() if len(v) >= MIN_QUESTION}
    counts = considered(sheets)
    # Every topic tags its cards, so search finds "sleep" before it has a page.
    topics_of: dict[str, list[str]] = {}
    for s, v in by_topic.items():
        for c in v:
            topics_of.setdefault(c["nct"], []).append(s)
    kinds_count: dict[str, int] = {}
    for c in cards:
        kinds_count[c["intervention_category"]] = kinds_count.get(c["intervention_category"], 0) + 1
    kinds = sorted(k for k, n in kinds_count.items() if n >= 3)
    topics = [(s, t) for s, t, _a, _b in QUESTIONS if s in qs]

    global INDEX_V
    index_json = json.dumps(search_index(cards, topics_of, set(qs)), separators=(",", ":"))
    INDEX_V = hashlib.sha256(index_json.encode()).hexdigest()[:8]
    pages: dict[str, str] = {
        "index.html": home(cards, qs, counts, report, topics, kinds),
        "explore.html": explore(cards, topics, kinds),
        "method.html": method(cards, report, qs, counts),
    }
    for s, t, _a, _b in QUESTIONS:
        if s in qs:
            pages[f"q/{s}.html"] = question_page(s, t, qs[s], counts.get(s, 0))
    for c in cards:
        first = next((s for s in topics_of.get(c["nct"], []) if s in qs), None)
        related = [r for r in qs.get(first, []) if r["nct"] != c["nct"]][:3] if first else []
        pages[f"trial/{c['nct']}.html"] = trial_page(c, related)
    pages["404.html"] = not_found_page()
    for nct, reason in suppress.items():
        pages[f"trial/{nct}.html"] = removed_page(nct, reason, date)

    problems = check_pages(pages)
    if problems:
        raise SystemExit("Site build blocked:\n" + "\n".join(problems[:30]))

    if out.exists():
        shutil.rmtree(out)
    for p, page in pages.items():
        fp = out / p
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(page)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / "assets" / "style.css").write_text(CSS)
    (out / "assets" / "site.js").write_text(SITE_JS)
    (out / "assets" / "track.js").write_text(TRACK_JS)
    (out / "assets" / "search.js").write_text(SEARCH_JS)
    (out / "assets" / "index.json").write_text(index_json)
    for f in ("og.png", "favicon.svg"):
        shutil.copyfile(STATIC / f, out / "assets" / f)
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / "data" / "trials.json").write_text(json.dumps([public(c) for c in cards], indent=1))
    (out / "data" / "trials.csv").write_text(to_csv(cards))
    return {"cards": len(cards), "removed": len(suppress), "questions": {s: len(v) for s, v in qs.items()},
            "too_small": {s: len(v) for s, v in by_topic.items() if s not in qs}, "pages": len(pages),
            "files": sum(1 for _ in out.rglob("*") if _.is_file())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--out", default=str(SITE))
    a = ap.parse_args()
    print(json.dumps(build(a.snapshot or latest_snapshot(), Path(a.out)), indent=1))


if __name__ == "__main__":
    main()
