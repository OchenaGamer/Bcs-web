#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
==========================================================================
  Bangladesh Cyber Spectre (BCS) — Telegram Bot
  আপনার ওয়েবসাইটের (index.html) সব ফিচার টেলিগ্রাম বটে:
  Home • About • Team • Services • Courses & Shop (Cart/Order) • Tools Store
  How We Work • Thread Scanner • Research & Projects • Join Team • Hire Member
  Report a Case • Contact Us • Follow Us

  ডেটা আসে/যায় আপনার সাইটের Firebase Realtime Database-এই (একই পাথ),
  তাই আপনার Admin App থেকে সব কিছু আগের মতোই কন্ট্রোল হবে।

  চালানোর নিয়ম:
      pip install -r requirements.txt
      python bcs_bot.py
==========================================================================
"""
import asyncio
import base64
import html
import io
import json
import logging
import os
import random
import re
import time
from urllib.parse import unquote, urlsplit

import httpx

# এই বটটি python-telegram-bot v20+ ব্যবহার করে।
# ভুল "telegram" প্যাকেজ বা পুরোনো ভার্সন থাকলে পরিষ্কার নির্দেশনা দেখাবে।
try:
    from telegram import (
        BotCommand,
        InlineKeyboardButton as Btn,
        InlineKeyboardMarkup as Kb,
        ReplyKeyboardMarkup,
        Update,
    )
    from telegram.constants import ChatAction, ParseMode
    from telegram.error import BadRequest, Forbidden, TelegramError
    from telegram.ext import (
        Application,
        CallbackQueryHandler,
        CommandHandler,
        ContextTypes,
        MessageHandler,
        PicklePersistence,
        TypeHandler,
        filters,
    )
except ImportError as exc:
    raise SystemExit(
        "\\n❌ Telegram লাইব্রেরি ঠিকভাবে ইনস্টল নেই অথবা ভুল 'telegram' প্যাকেজ ইনস্টল আছে।"
        "\\nTermux-এ নিচের কমান্ডগুলো একে একে চালান:"
        "\\n  python -m pip uninstall telegram -y"
        "\\n  python -m pip install --upgrade python-telegram-bot httpx pillow"
        "\\nতারপর আবার চালান: python bcs_bot.py"
        f"\\n\\nমূল ImportError: {exc}"
    ) from exc

try:  # ছবি ছোট (compress) করার জন্য — না থাকলেও বট চলবে
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

# ==========================================================================
#  ⚙️  কনফিগারেশন — শুধু এই অংশটুকু বদলান
# ==========================================================================
# 1) @BotFather থেকে নেওয়া নতুন বট টোকেন এখানে বসান (অথবা BOT_TOKEN নামে environment variable দিন)
BOT_TOKEN = os.getenv("BOT_TOKEN") or "9030936773:AAHthtcsxk6658AKJ9NvyyUDr2vbZ1kbuZo"

# 2) অ্যাডমিন চ্যাট আইডি (যাদের কাছে নতুন ফর্ম/অর্ডারের নোটিফিকেশন যাবে + /stats /broadcast চালাতে পারবে)
#    উদাহরণ: [7752568196]   (ফাঁকা রাখলে নোটিফিকেশন যাবে না)
ADMIN_CHAT_IDS = [int(x) for x in re.split(r"[,\s]+", os.getenv("ADMIN_CHAT_IDS", "")) if x.strip().lstrip("-").isdigit()] or []

# 3) Firebase Realtime Database (আপনার সাইটের firebaseConfig.databaseURL)
FIREBASE_DB_URL = os.getenv("FIREBASE_DB_URL") or "https://bcs-official-website-default-rtdb.firebaseio.com"

SITE_NAME = "Bangladesh Cyber Spectre"
CACHE_TTL = 90          # সেকেন্ড: Firebase থেকে আনা ডেটা কতক্ষণ মনে রাখবে
COOLDOWN = 20           # সেকেন্ড: একই ফর্ম বারবার সাবমিট ঠেকাতে (সাইটের মতোই ২০ সে.)
PAGE = 6                # এক পেজে কতগুলো আইটেম
TAG_TELEGRAM = True     # সাবমিশনের টেক্সটের শেষে "via Telegram" ইউজার-ইনফো যোগ হবে (অ্যাডমিন যোগাযোগের জন্য)
DATA_FILE = os.getenv("BOT_DATA_FILE", "bcs_bot_data.pkl")
# ==========================================================================

logging.basicConfig(format="%(asctime)s | %(levelname)s | %(name)s | %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bcs-bot")

HTML = ParseMode.HTML

BD_RE = re.compile(r"^(?:\+?88)?01[3-9]\d{8}$")
BD_ORDER_RE = re.compile(r"^(?:\+?88)?01[3-9]\d{8,9}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
LINK_RE = re.compile(r"^https?://\S+\.\S+$", re.I)

DEFAULT_SOCIAL = {
    "discord": "https://discord.gg/JpEMcm8N4t",
    "youtube": "https://www.youtube.com/@BDCyberSpectre",
    "github": "https://github.com/bangladeshcyberspectre",
}

# ==========================================================================
#  📄 ওয়েবসাইটের স্ট্যাটিক কনটেন্ট (About Us ইত্যাদি) — index.html থেকে নেওয়া
# ==========================================================================
ABOUT_SECTIONS = {
 "who": "<b>WHO WE ARE ?</b>\n\n<b>Bangladesh Cyber Spectre (BCS)</b> একটি সাইবার নিরাপত্তা, এথিক্যাল হ্যাকিং, প্রযুক্তিগত গবেষণা এবং ডিজিটাল সচেতনতাভিত্তিক কমিউনিটি। প্রযুক্তির নিরাপদ ব্যবহার নিশ্চিত করা, সাইবার নিরাপত্তা সম্পর্কে জ্ঞান ছড়িয়ে দেওয়া এবং দায়িত্বশীল প্রযুক্তি চর্চায় আগ্রহী ব্যক্তিদের একটি কার্যকর কমিউনিটির আওতায় নিয়ে আসাই আমাদের মূল উদ্দেশ্য।\n\nবর্তমান বিশ্বে ইন্টারনেট ও ডিজিটাল প্রযুক্তি মানুষের দৈনন্দিন জীবনের অবিচ্ছেদ্য অংশ। শিক্ষা, যোগাযোগ, ব্যবসা, বিনোদন কিংবা ব্যক্তিগত তথ্য সংরক্ষণ—প্রতিটি ক্ষেত্রেই প্রযুক্তির ব্যবহার বাড়ছে। একই সঙ্গে বাড়ছে অনলাইন প্রতারণা, ফিশিং, অ্যাকাউন্টের নিরাপত্তা ঝুঁকি, তথ্যের অপব্যবহার এবং বিভিন্ন ধরনের সাইবার হুমকি।\n\nআমরা বিশ্বাস করি, এসব ঝুঁকি মোকাবিলার অন্যতম গুরুত্বপূর্ণ উপায় হলো সঠিক জ্ঞান, সচেতনতা, গবেষণা এবং দায়িত্বশীল প্রযুক্তিগত দক্ষতা।\n\nBCS এমন একটি পরিবেশ গড়ে তুলতে চায়, যেখানে নতুন শিক্ষার্থী থেকে শুরু করে প্রযুক্তিতে আগ্রহী ব্যক্তিরা একসঙ্গে শিখতে, নিজেদের দক্ষতা উন্নত করতে, জ্ঞান বিনিময় করতে এবং নিরাপদ ডিজিটাল পরিবেশ তৈরিতে অবদান রাখতে পারে।\n\n<i>আমাদের কাছে সাইবার নিরাপত্তা শুধু প্রযুক্তিগত দক্ষতা অর্জনের বিষয় নয়; এটি দায়িত্ব, সততা, সচেতনতা এবং মানুষের ডিজিটাল নিরাপত্তার প্রতি অঙ্গীকার।</i>",
 "what": "<b>WHAT WE DO</b>\nআমরা কী কী করি?\n\n<b>Cybersecurity Education</b>\n\nসাইবার নিরাপত্তা সম্পর্কে মৌলিক ধারণা থেকে শুরু করে ধাপে ধাপে প্রযুক্তিগত জ্ঞান ও দক্ষতা অর্জনে আগ্রহীদের সহায়তা করা আমাদের অন্যতম লক্ষ্য।\n\n<b>আমাদের শেখার বিষয়গুলোর মধ্যে রয়েছে:</b>\n• সাইবার নিরাপত্তার মৌলিক ধারণা।\n• ইন্টারনেট, নেটওয়ার্ক ও ওয়েব প্রযুক্তির পরিচিতি।\n• Linux ও কমান্ড লাইন ব্যবহারের প্রাথমিক জ্ঞান।\n• ওয়েবসাইট ও ওয়েব অ্যাপ্লিকেশনের নিরাপত্তা।\n• Authentication ও Authorization সম্পর্কে ধারণা।\n• সাধারণ নিরাপত্তা দুর্বলতা এবং সেগুলো প্রতিরোধের উপায়।\n• নিরাপদ পাসওয়ার্ড ও অ্যাকাউন্ট ব্যবস্থাপনা।\n• ডিজিটাল গোপনীয়তা ও ব্যক্তিগত তথ্যের সুরক্ষা।\n• নিরাপদ ও দায়িত্বশীল গবেষণার পদ্ধতি।\n\n<b>Ethical Hacking &amp; Security Research</b>\n\nএথিক্যাল হ্যাকিং ও নিরাপত্তা গবেষণার মাধ্যমে প্রযুক্তিগত ব্যবস্থার দুর্বলতা সম্পর্কে জানা এবং সেগুলো কীভাবে প্রতিরোধ করা যায় তা শেখা আমাদের কার্যক্রমের একটি গুরুত্বপূর্ণ অংশ।\n\n<b>গবেষণার ক্ষেত্র:</b>\n• ওয়েবসাইট ও ওয়েব অ্যাপ্লিকেশনের নিরাপত্তা।\n• নেটওয়ার্ক নিরাপত্তা।\n• Linux ও সার্ভার নিরাপত্তা।\n• মোবাইল অ্যাপ্লিকেশনের নিরাপত্তা।\n• সাধারণ নিরাপত্তা দুর্বলতা বিশ্লেষণ।\n• নিরাপত্তা সচেতনতামূলক প্রযুক্তিগত গবেষণা।\n• নিরাপত্তা টুল ও শিক্ষামূলক প্রজেক্ট।এসব কার্যক্রম কেবল নিজস্ব ল্যাব, অনুমোদিত পরিবেশ অথবা যথাযথ অনুমতিপ্রাপ্ত সিস্টেমে পরিচালিত হবে। অনুমতি ছাড়া কোনো সিস্টেমে প্রবেশ, পরীক্ষা বা তথ্য সংগ্রহ আমাদের নীতির অংশ নয়।\n\n<b>Digital Safety &amp; Awareness</b>\n\nসাধারণ মানুষকে অনলাইন ঝুঁকি সম্পর্কে সচেতন করা এবং দৈনন্দিন ডিজিটাল জীবনকে আরও নিরাপদ করতে সহায়তা করা আমাদের অন্যতম গুরুত্বপূর্ণ উদ্দেশ্য।\n\n<b>আমাদের সচেতনতামূলক বিষয়গুলো:</b>\n• ফিশিং লিংক ও ভুয়া ওয়েবসাইট শনাক্ত করা।\n• অনলাইন প্রতারণা থেকে সতর্ক থাকা।\n• OTP ও আর্থিক তথ্যের নিরাপত্তা।\n• সামাজিক যোগাযোগমাধ্যমের অ্যাকাউন্ট সুরক্ষা।\n• ব্যক্তিগত ছবি ও তথ্যের গোপনীয়তা।\n• অনলাইন হয়রানি ও সাইবার বুলিং সম্পর্কে সচেতনতা।\n• সন্দেহজনক অ্যাপ ও ওয়েবসাইট সম্পর্কে সতর্কতা।\n• নিরাপদ Wi-Fi ও ইন্টারনেট ব্যবহারের নিয়ম।\n• ডিজিটাল প্রমাণ সংরক্ষণ ও সঠিকভাবে অভিযোগ জানানোর ধারণা।\n\n<i>আমাদের উদ্দেশ্য শুধু ঝুঁকির কথা বলা নয়; বরং মানুষকে ঝুঁকি চেনা, সতর্ক থাকা এবং নিরাপদ সিদ্ধান্ত নেওয়ার জ্ঞান দেওয়া।</i>\n\n<b>Community Learning &amp; Skill Development</b>\n\nএকটি শক্তিশালী কমিউনিটি গড়ে ওঠে পারস্পরিক সহযোগিতা, জ্ঞান বিনিময় এবং নিয়মিত শেখার মাধ্যমে।\n\nআমরা সদস্যদের জন্য এমন একটি পরিবেশ তৈরি করতে চাই, যেখানে তারা একে অপরের কাছ থেকে শিখতে পারবে, প্রযুক্তিগত সমস্যা নিয়ে আলোচনা করতে পারবে, দলগতভাবে শিক্ষামূলক প্রজেক্টে অংশ নিতে পারবে এবং নিজেদের দক্ষতা উন্নত করতে পারবে।\n\n<b>Projects, Tools &amp; Innovation</b>\n\nপ্রযুক্তিগত জ্ঞানকে বাস্তবমুখী কাজে রূপ দেওয়ার জন্য শিক্ষামূলক প্রজেক্ট, গবেষণা এবং নিরাপত্তা-সচেতনতামূলক টুল তৈরিতে আগ্রহীদের উৎসাহিত করা আমাদের লক্ষ্য।\n\n<b>এ ধরনের কাজের মধ্যে থাকতে পারে:</b>\n• শিক্ষামূলক সাইবার নিরাপত্তা টুল।\n• নিরাপদ ওয়েব অ্যাপ্লিকেশন প্রজেক্ট।\n• ডিজিটাল সচেতনতামূলক রিসোর্স।\n• নিরাপত্তা বিশ্লেষণ ও গবেষণামূলক প্রজেক্ট।\n• প্রযুক্তিগত ডকুমেন্টেশন।\n• নতুনদের জন্য শেখার উপযোগী গাইড ও রিসোর্স।\n\n<b>Responsible Security Practices</b>\n\nপ্রযুক্তিগত দক্ষতার পাশাপাশি নৈতিকতা ও দায়িত্ববোধ থাকা অত্যন্ত জরুরি।\n\nতাই BCS-এর প্রতিটি কার্যক্রমে গুরুত্ব পাবে আইন ও অনুমতির প্রতি শ্রদ্ধা, ব্যক্তিগত তথ্যের গোপনীয়তা, গবেষণার ক্ষেত্রে সততা, নিরাপত্তা দুর্বলতা দায়িত্বশীলভাবে জানানো এবং কোনো ধরনের ক্ষতিকর বা অননুমোদিত কার্যক্রম থেকে বিরত থাকা।",
 "mission": "<b>OUR MISSION</b>\nআমাদের লক্ষ্য ও উদ্দেশ্য\n\nআমাদের মিশন হলো একটি জ্ঞানভিত্তিক, দক্ষ, সচেতন এবং দায়িত্বশীল সাইবার নিরাপত্তা কমিউনিটি গড়ে তোলা, যেখানে প্রযুক্তিতে আগ্রহী ব্যক্তিরা সঠিক দিকনির্দেশনা, শেখার সুযোগ এবং পারস্পরিক সহযোগিতার মাধ্যমে নিজেদের দক্ষতা উন্নত করতে পারে।\n\nআমরা এমন একটি পরিবেশ তৈরি করতে চাই, যেখানে সাইবার নিরাপত্তা সম্পর্কে শেখা শুধু তাত্ত্বিক আলোচনার মধ্যে সীমাবদ্ধ থাকবে না; বরং নিরাপদ ও অনুমোদিত পরিবেশে বাস্তবভিত্তিক অনুশীলন, গবেষণা এবং সমস্যা সমাধানের মধ্য দিয়ে জ্ঞানকে কার্যকর দক্ষতায় রূপান্তর করা সম্ভব হবে।\n\n<b>আমাদের মিশনের প্রধান দিকগুলো:</b>\n• সাইবার নিরাপত্তা সম্পর্কে সঠিক ও কার্যকর জ্ঞান ছড়িয়ে দেওয়া।\n• নতুনদের জন্য শেখার উপযোগী পরিবেশ ও দিকনির্দেশনা তৈরি করা।\n• এথিক্যাল হ্যাকিং ও নিরাপত্তা গবেষণায় দায়িত্বশীল চর্চা উৎসাহিত করা।\n• সদস্যদের প্রযুক্তিগত দক্ষতা, বিশ্লেষণ ক্ষমতা ও সমস্যা সমাধানের যোগ্যতা বৃদ্ধি করা।\n• সাধারণ মানুষকে ডিজিটাল ঝুঁকি সম্পর্কে সচেতন করা।\n• অনলাইন নিরাপত্তা ও ব্যক্তিগত তথ্য সুরক্ষার গুরুত্ব তুলে ধরা।\n• দলগত সহযোগিতা ও জ্ঞান বিনিময়ের সংস্কৃতি তৈরি করা।\n• প্রযুক্তির ইতিবাচক ও নিরাপদ ব্যবহারে অবদান রাখা।",
 "vision": "<b>OUR VISION</b>\nআমাদের ভবিষ্যৎ ভাবনা\n\nআমাদের ভিশন হলো বাংলাদেশে একটি দক্ষ, সচেতন, দায়িত্বশীল এবং জ্ঞাননির্ভর সাইবার নিরাপত্তা কমিউনিটি হিসেবে নিজেদের প্রতিষ্ঠিত করা, যা প্রযুক্তিগত শিক্ষা, নিরাপত্তা গবেষণা এবং ডিজিটাল সচেতনতার মাধ্যমে একটি নিরাপদ ডিজিটাল সমাজ গঠনে অবদান রাখবে।\n\nআমরা এমন একটি ভবিষ্যৎ কল্পনা করি, যেখানে প্রযুক্তি ব্যবহারকারী মানুষ শুধু প্রযুক্তির সুবিধা গ্রহণ করবে না; বরং প্রযুক্তির সম্ভাব্য ঝুঁকি বুঝবে, নিজের তথ্যের নিরাপত্তা সম্পর্কে সচেতন থাকবে এবং অনলাইনে দায়িত্বশীল আচরণ করবে।\n\n<b>আমাদের দীর্ঘমেয়াদি স্বপ্ন:</b>\n• সাইবার নিরাপত্তা শিক্ষার জন্য একটি শক্তিশালী ও সহযোগিতামূলক কমিউনিটি গড়ে তোলা।\n• দক্ষ ও নৈতিকতাসম্পন্ন নতুন প্রজন্ম তৈরি করতে ভূমিকা রাখা।\n• বাংলাদেশে ডিজিটাল নিরাপত্তা সচেতনতা বৃদ্ধিতে অবদান রাখা।\n• মানসম্মত প্রযুক্তিগত গবেষণা ও শিক্ষামূলক প্রজেক্ট পরিচালনার পরিবেশ তৈরি করা।\n• নিরাপত্তা গবেষক, শিক্ষার্থী ও প্রযুক্তিপ্রেমীদের মধ্যে জ্ঞান বিনিময়ের সুযোগ বৃদ্ধি করা।\n• দেশীয় ও আন্তর্জাতিক পর্যায়ে দায়িত্বশীল প্রযুক্তিগত সহযোগিতার সুযোগ তৈরি করা।\n• নিরাপদ প্রযুক্তি ব্যবহারের সংস্কৃতি ছড়িয়ে দেওয়া।",
 "goals": "<b>OUR GOALS</b>\nআমাদের প্রধান লক্ষ্যসমূহ\n\nBCS-এর লক্ষ্য শুধু একটি কমিউনিটি পরিচালনা করা নয়; বরং দীর্ঘমেয়াদে একটি সুসংগঠিত, দক্ষ এবং কার্যকর প্রযুক্তিগত প্ল্যাটফর্ম গড়ে তোলা।\n\n<b>01</b>\n\n<b>Knowledge Development</b>\n\nসদস্যদের সাইবার নিরাপত্তা ও প্রযুক্তিগত বিষয়ে মৌলিক থেকে উন্নত পর্যায়ের জ্ঞান অর্জনে সহায়তা করা।\n\n<b>02</b>\n\n<b>Technical Skill Development</b>\n\nনিয়মিত শেখা, অনুশীলন, গবেষণা এবং দলগত কাজের মাধ্যমে সদস্যদের বাস্তবমুখী প্রযুক্তিগত দক্ষতা বৃদ্ধি করা।\n\n<b>03</b>\n\n<b>Ethical Hacking Awareness</b>\n\nএথিক্যাল হ্যাকিংয়ের উদ্দেশ্য, নিয়ম, অনুমতির গুরুত্ব এবং দায়িত্বশীল গবেষণার সংস্কৃতি প্রতিষ্ঠা করা।\n\n<b>04</b>\n\n<b>Digital Awareness</b>\n\nসাধারণ মানুষের মধ্যে অনলাইন প্রতারণা, ফিশিং, অ্যাকাউন্ট নিরাপত্তা, গোপনীয়তা এবং ডিজিটাল ঝুঁকি সম্পর্কে সচেতনতা তৈরি করা।\n\n<b>05</b>\n\n<b>Research &amp; Innovation</b>\n\nনতুন প্রযুক্তি, নিরাপত্তা সমস্যা এবং প্রতিরোধমূলক পদ্ধতি নিয়ে গবেষণা ও শিক্ষামূলক উদ্ভাবনকে উৎসাহিত করা।\n\n<b>06</b>\n\n<b>Team Collaboration</b>\n\nসদস্যদের মধ্যে পারস্পরিক সহযোগিতা, দায়িত্ব ভাগাভাগি, যোগাযোগ এবং দলগত সমস্যা সমাধানের দক্ষতা তৈরি করা।\n\n<b>07</b>\n\n<b>Practical Learning Environment</b>\n\nনিরাপদ ও অনুমোদিত ল্যাব, অনুশীলন এবং শিক্ষামূলক প্রজেক্টের মাধ্যমে বাস্তব অভিজ্ঞতা অর্জনের সুযোগ তৈরি করা।\n\n<b>08</b>\n\n<b>Community Expansion</b>\n\nসাইবার নিরাপত্তায় আগ্রহী নতুন শিক্ষার্থীদের যুক্ত করে একটি সক্রিয়, শৃঙ্খলাবদ্ধ ও জ্ঞানভিত্তিক কমিউনিটি গড়ে তোলা।\n\n<b>09</b>\n\n<b>Public Contribution</b>\n\nসাইবার নিরাপত্তা ও ডিজিটাল সচেতনতা সম্পর্কিত শিক্ষামূলক তথ্য, নির্দেশিকা এবং জনসচেতনতামূলক উদ্যোগের মাধ্যমে মানুষের উপকারে আসা।\n\n<b>10</b>\n\n<b>Long-Term Development</b>\n\nএকটি সুসংগঠিত কাঠামো, দক্ষ নেতৃত্ব, মানসম্মত প্রশিক্ষণ এবং ধারাবাহিক কার্যক্রমের মাধ্যমে BCS-কে দীর্ঘমেয়াদে এগিয়ে নেওয়া।",
 "principles": "<b>OUR CORE PRINCIPLES</b>\nআমাদের মূল নীতিমালা\n\nBCS-এর প্রতিটি কার্যক্রম চারটি মূল নীতির ওপর প্রতিষ্ঠিত।\n\n<b>LEARN</b> — শেখা\n\nপ্রতিনিয়ত নতুন জ্ঞান অর্জন করা, ভুল থেকে শিক্ষা নেওয়া এবং নিজেদের দক্ষতা উন্নত করার মানসিকতা বজায় রাখা।\n\n<b>RESEARCH</b> — গবেষণা\n\nপ্রশ্ন করা, বিশ্লেষণ করা, তথ্য যাচাই করা এবং নিরাপদ ও অনুমোদিত উপায়ে নতুন বিষয় অনুসন্ধান করা।\n\n<b>DEFEND</b> — প্রতিরোধ ও সুরক্ষা\n\nডিজিটাল ঝুঁকি সম্পর্কে সচেতন থাকা, নিরাপত্তা দুর্বলতা বোঝা এবং সম্ভাব্য হুমকি প্রতিরোধের জ্ঞান অর্জন করা।\n\n<b>PROTECT</b> — সুরক্ষা নিশ্চিত করা\n\nমানুষের ব্যক্তিগত তথ্য, ডিজিটাল সম্পদ, গোপনীয়তা এবং নিরাপদ প্রযুক্তি ব্যবহারের অধিকারকে গুরুত্ব দেওয়া।\n\n<i>এই চারটি নীতিই BCS-এর পরিচয়, উদ্দেশ্য এবং কাজের ভিত্তি।</i>",
 "values": "<b>OUR VALUES</b>\nআমরা যে মূল্যবোধে বিশ্বাস করি\n\n<b>Integrity — সততা</b>\n\nপ্রতিটি কাজের ক্ষেত্রে সত্যনিষ্ঠা, স্বচ্ছতা ও বিশ্বাসযোগ্যতা বজায় রাখা।\n\n<b>Responsibility — দায়িত্বশীলতা</b>\n\nনিজের জ্ঞান ও দক্ষতা এমনভাবে ব্যবহার করা, যাতে অন্যের ক্ষতি না হয়।\n\n<b>Discipline — শৃঙ্খলা</b>\n\nনিয়ম, সময়, দায়িত্ব এবং সাংগঠনিক কাঠামোর প্রতি শ্রদ্ধাশীল থাকা।\n\n<b>Collaboration — সহযোগিতা</b>\n\nএকে অপরকে সাহায্য করা, জ্ঞান ভাগ করে নেওয়া এবং সম্মিলিতভাবে এগিয়ে যাওয়া।\n\n<b>Continuous Learning — ধারাবাহিক শিক্ষা</b>\n\nপ্রযুক্তির পরিবর্তনের সঙ্গে নিজেদের জ্ঞান ও দক্ষতা নিয়মিত উন্নত করা।\n\n<b>Respect &amp; Privacy — সম্মান ও গোপনীয়তা</b>\n\nপ্রত্যেকের মতামত, ব্যক্তিগত তথ্য এবং ডিজিটাল অধিকারকে সম্মান করা।",
 "how": "<b>HOW WE WORK</b>\nআমরা কীভাবে কাজ করি?\n\nBCS একটি সুসংগঠিত ও সহযোগিতামূলক কাঠামোর মাধ্যমে কাজ করার লক্ষ্য রাখে। আমাদের কার্যক্রমে পরিকল্পনা, দায়িত্ব বণ্টন, শেখা, গবেষণা, পর্যালোচনা এবং ফলাফল মূল্যায়ন গুরুত্ব পায়।\n\n<b>আমাদের কাজের পদ্ধতির মধ্যে রয়েছে:</b>\n• নির্দিষ্ট লক্ষ্য ও পরিকল্পনা অনুযায়ী কার্যক্রম পরিচালনা।\n• সদস্যদের দক্ষতা ও আগ্রহ অনুযায়ী দায়িত্ব প্রদান।\n• প্রশিক্ষণ, আলোচনা ও জ্ঞান বিনিময়ের ব্যবস্থা।\n• দলগত শিক্ষামূলক প্রজেক্ট ও গবেষণায় অংশগ্রহণ।\n• কাজের অগ্রগতি পর্যালোচনা ও প্রয়োজনীয় সহায়তা প্রদান।\n• নিরাপত্তা, অনুমতি, গোপনীয়তা ও নৈতিকতার নিয়ম অনুসরণ।\n\n<i>আমরা বিশ্বাস করি, একটি ভালো টিম শুধু সদস্যসংখ্যার মাধ্যমে শক্তিশালী হয় না; বরং সদস্যদের জ্ঞান, দায়িত্ববোধ, শৃঙ্খলা এবং সম্মিলিত প্রচেষ্টার মাধ্যমে শক্তিশালী হয়ে ওঠে।</i>",
 "whojoin": "<b>WHO CAN BE A PART OF BCS?</b>\nকারা আমাদের সঙ্গে যুক্ত হতে পারে?\n\nযারা সাইবার নিরাপত্তা, এথিক্যাল হ্যাকিং, প্রযুক্তিগত গবেষণা, ডিজিটাল নিরাপত্তা কিংবা প্রযুক্তি সম্পর্কে শিখতে ও নিজেদের দক্ষতা উন্নত করতে আগ্রহী, তারা BCS-এর কার্যক্রমে যুক্ত হওয়ার জন্য আগ্রহ প্রকাশ করতে পারে।\n\nআমরা আগ্রহ, শেখার মানসিকতা, সততা, দায়িত্বশীলতা এবং দলগতভাবে কাজ করার মনোভাবকে গুরুত্ব দিই।\n\n<i>আমাদের কাছে শুরুতেই সবকিছু জানা জরুরি নয়। বরং শেখার ইচ্ছা, নিয়ম মেনে চলা এবং নিজের জ্ঞানকে ইতিবাচক কাজে ব্যবহার করার মানসিকতাই বেশি গুরুত্বপূর্ণ।</i>",
 "commit": "<b>OUR COMMITMENT</b>\nআমাদের অঙ্গীকার\n\nআমরা প্রযুক্তিগত জ্ঞানকে দায়িত্বশীলভাবে ব্যবহার করতে, ডিজিটাল সচেতনতা ছড়িয়ে দিতে এবং নিরাপদ প্রযুক্তি ব্যবহারের সংস্কৃতি গড়ে তুলতে প্রতিশ্রুতিবদ্ধ।\n\nআমাদের প্রতিটি উদ্যোগের কেন্দ্রে থাকবে জ্ঞান, গবেষণা, নিরাপত্তা, সততা এবং মানুষের ডিজিটাল অধিকার।\n\nআমরা এমন একটি কমিউনিটি গড়ে তুলতে চাই, যেখানে শেখার সুযোগ থাকবে, গবেষণার পরিবেশ থাকবে, পারস্পরিক সহযোগিতা থাকবে এবং প্রতিটি সদস্য ইতিবাচক পরিবর্তনে অবদান রাখার সুযোগ পাবে।"
}

CONTENT_DEFAULTS = {
 "who_p1": "বর্তমান বিশ্বে ইন্টারনেট ও ডিজিটাল প্রযুক্তি মানুষের দৈনন্দিন জীবনের অবিচ্ছেদ্য অংশ। শিক্ষা, যোগাযোগ, ব্যবসা, বিনোদন কিংবা ব্যক্তিগত তথ্য সংরক্ষণ—প্রতিটি ক্ষেত্রেই প্রযুক্তির ব্যবহার বাড়ছে। একই সঙ্গে বাড়ছে অনলাইন প্রতারণা, ফিশিং, অ্যাকাউন্টের নিরাপত্তা ঝুঁকি, তথ্যের অপব্যবহার এবং বিভিন্ন ধরনের সাইবার হুমকি।",
 "who_p2": "আমরা বিশ্বাস করি, এসব ঝুঁকি মোকাবিলার অন্যতম গুরুত্বপূর্ণ উপায় হলো সঠিক জ্ঞান, সচেতনতা, গবেষণা এবং দায়িত্বশীল প্রযুক্তিগত দক্ষতা।",
 "who_p3": "BCS এমন একটি পরিবেশ গড়ে তুলতে চায়, যেখানে নতুন শিক্ষার্থী থেকে শুরু করে প্রযুক্তিতে আগ্রহী ব্যক্তিরা একসঙ্গে শিখতে, নিজেদের দক্ষতা উন্নত করতে, জ্ঞান বিনিময় করতে এবং নিরাপদ ডিজিটাল পরিবেশ তৈরিতে অবদান রাখতে পারে।",
 "who_quote": "আমাদের কাছে সাইবার নিরাপত্তা শুধু প্রযুক্তিগত দক্ষতা অর্জনের বিষয় নয়; এটি দায়িত্ব, সততা, সচেতনতা এবং মানুষের ডিজিটাল নিরাপত্তার প্রতি অঙ্গীকার।",
 "mission_lead": "আমাদের মিশন হলো একটি জ্ঞানভিত্তিক, দক্ষ, সচেতন এবং দায়িত্বশীল সাইবার নিরাপত্তা কমিউনিটি গড়ে তোলা, যেখানে প্রযুক্তিতে আগ্রহী ব্যক্তিরা সঠিক দিকনির্দেশনা, শেখার সুযোগ এবং পারস্পরিক সহযোগিতার মাধ্যমে নিজেদের দক্ষতা উন্নত করতে পারে।",
 "vision_lead": "আমাদের ভিশন হলো বাংলাদেশে একটি দক্ষ, সচেতন, দায়িত্বশীল এবং জ্ঞাননির্ভর সাইবার নিরাপত্তা কমিউনিটি হিসেবে নিজেদের প্রতিষ্ঠিত করা, যা প্রযুক্তিগত শিক্ষা, নিরাপত্তা গবেষণা এবং ডিজিটাল সচেতনতার মাধ্যমে একটি নিরাপদ ডিজিটাল সমাজ গঠনে অবদান রাখবে।",
 "cta_text": "একটি নিরাপদ ও সচেতন ডিজিটাল ভবিষ্যৎ গড়ে তোলার যাত্রায় BCS-এর সঙ্গে যুক্ত হোন।",
 "work_sub": "Discover our complete workflow and how we work to build a safer digital world.",
 "work_1_a": "Identify the",
 "work_1_b": "Threat",
 "work_1_d": "We first analyze and identify potential cyber threats, vulnerabilities and risks.",
 "work_2_a": "Research &",
 "work_2_b": "Analyze",
 "work_2_d": "Our team conducts deep research and technical analysis on the threat.",
 "work_3_a": "Develop",
 "work_3_b": "Solutions",
 "work_3_d": "We create effective strategies, tools and solutions to tackle the threat.",
 "work_4_a": "Collaborate &",
 "work_4_b": "Share",
 "work_4_d": "We work together and share knowledge with our community and members.",
 "work_5_a": "Implement &",
 "work_5_b": "Monitor",
 "work_5_d": "We implement our solutions and continuously monitor for new risks.",
 "work_6_a": "Build a Safer",
 "work_6_b": "Digital World",
 "work_6_d": "Our ultimate goal is to build a secure, aware and cyber-safe digital world.",
 "home_desc": "Bangladesh Cyber Spectre (BCS) provides ethical hacking, security research and cyber defense for a safer digital world."
}


ABOUT_ORDER = [
    ("who", "🧭 Who We Are"), ("what", "🛠 What We Do"), ("mission", "🎯 Mission"),
    ("vision", "👁 Vision"), ("goals", "🏁 Goals"), ("principles", "🧱 Core Principles"),
    ("values", "💎 Values"), ("how", "⚙️ How We Work"), ("whojoin", "🙋 Who Can Join"),
    ("commit", "🤝 Commitment"),
]
HOME_SERVICES = ["Vulnerability Assessment", "Security Audit & Risk Analysis", "Digital Defense & Incident Response"]
WORK_ICONS = ["🔎", "🧪", "🛡", "🤝", "📡", "🌍"]
ROLE_LABEL = {"ceo": "Chief Executive Officer", "manager": "Manager", "moderator": "Moderator", "member": "Team Member"}
ROLE_EMOJI = {"ceo": "👑", "manager": "🧭", "moderator": "🛡", "member": "👤"}
ROLE_ORDER = ["ceo", "manager", "moderator", "member"]
KINDS = [
    ("guides", "📘 Security Guides", "Security Guide"),
    ("tools", "🧰 Tools & Scripts", "Tool / Script"),
    ("ebooks", "📚 E-Books", "E-Book"),
    ("cheatsheets", "🗒 Cheatsheets", "Cheatsheet"),
]
PRODUCT_CATS = [("all", "All"), ("tools", "🛡 Cyber Tools"), ("ebooks", "📖 E-Books"), ("experts", "🎓 Experts")]
CAT_LABEL = {"tools": "Tool", "ebooks": "E-Book", "experts": "Expert Resource"}

# ==========================================================================
#  🧰 ছোট ছোট হেল্পার
# ==========================================================================
def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=False)


def sstr(v, n: int) -> str:
    return v.strip()[:n] if isinstance(v, str) else ""


def num(v, mx) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 0
    return v if 0 <= v <= mx and v == v else 0


def taka(n) -> str:
    n = float(n)
    return "৳" + (f"{int(n):,}" if n == int(n) else f"{n:,.2f}")


def clip(s, n: int) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def safe_cut(text: str, limit: int = 4000) -> str:
    """HTML টেলিগ্রাম মেসেজ লিমিটে কাটে, ট্যাগ ভাঙলে ঠিক করে।"""
    if len(text) <= limit:
        return text
    cut = text[: limit - 20]
    nl = cut.rfind("\n")
    if nl > limit * 0.6:
        cut = cut[:nl]
    cut = re.sub(r"<[^>]*$", "", cut)
    cut = re.sub(r"&[a-z#0-9]*$", "", cut)
    for tag in ("b", "i", "code", "s", "u"):
        diff = len(re.findall(rf"<{tag}>", cut)) - len(re.findall(rf"</{tag}>", cut))
        cut += f"</{tag}>" * max(0, diff)
    return cut + "\n…"


def http_url(u) -> str:
    u = (u or "").strip() if isinstance(u, str) else ""
    try:
        p = urlsplit(u)
        return u if p.scheme in ("http", "https") and p.netloc else ""
    except ValueError:
        return ""


def data_uri_bytes(u: str):
    m = re.match(r"^data:(image/(?:png|jpe?g|webp|gif));base64,(.+)$", u or "", re.I | re.S)
    if not m:
        return None
    try:
        return base64.b64decode(m.group(2))
    except Exception:
        return None


def photo_src(u):
    """সাইটের ছবি (http লিংক বা data:image base64) টেলিগ্রামের জন্য রেডি করে।"""
    if not isinstance(u, str) or not u:
        return None
    if http_url(u):
        return u
    return data_uri_bytes(u)


def stars(r: float) -> str:
    f = round(r * 2) / 2
    out = ""
    for i in range(1, 6):
        out += "★" if i <= f else ("⯨" if i - 0.5 == f else "☆")
    return out


def as_list(v):
    if isinstance(v, list):
        return [sstr(x, 300) for x in v if isinstance(x, str) and x.strip()]
    if isinstance(v, dict):
        return [sstr(x, 300) for x in v.values() if isinstance(x, str) and x.strip()]
    if isinstance(v, str) and v.strip():
        return [x.strip() for x in re.split(r"[\n,]+", v) if x.strip()]
    return []


def to_list(obj):
    """Firebase object/array → [{id,...}] (visible!=false, order অনুযায়ী সাজানো)।"""
    items = []
    if isinstance(obj, dict):
        pairs = obj.items()
    elif isinstance(obj, list):
        pairs = [(str(i), v) for i, v in enumerate(obj)]
    else:
        pairs = []
    for k, v in pairs:
        if isinstance(v, dict) and v.get("visible") is not False:
            d = dict(v)
            d["id"] = str(k)
            items.append(d)
    items.sort(key=lambda x: x["order"] if isinstance(x.get("order"), (int, float)) else 1e9)
    return items


# --- Firebase push-id (সাইটের push() এর মতো একই ধরনের কী) ---
_PUSH = "-0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghijklmnopqrstuvwxyz"
_last_ts = 0
_last_rand = [0] * 12


def push_id() -> str:
    global _last_ts, _last_rand
    now = int(time.time() * 1000)
    dup = now == _last_ts
    _last_ts = now
    ts = [""] * 8
    n = now
    for i in range(7, -1, -1):
        ts[i] = _PUSH[n % 64]
        n //= 64
    out = "".join(ts)
    if not dup:
        _last_rand = [random.randrange(64) for _ in range(12)]
    else:
        for i in range(11, -1, -1):
            if _last_rand[i] == 63:
                _last_rand[i] = 0
            else:
                _last_rand[i] += 1
                break
    return out + "".join(_PUSH[i] for i in _last_rand)


# ==========================================================================
#  🔥 Firebase Realtime Database (REST) — সাইটের মতোই পাবলিক রিড/রাইট
# ==========================================================================
class Firebase:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self._http = None
        self.cache = {}

    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=25, follow_redirects=True)
        return self._http

    async def close(self):
        if self._http:
            await self._http.aclose()

    async def get(self, path: str, ttl: int = CACHE_TTL):
        c = self.cache.get(path)
        if c and time.time() - c[0] < ttl:
            return c[1]
        try:
            r = await self.http().get(f"{self.base}/{path}.json")
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            log.warning("Firebase GET %s failed: %s", path, e)
            return c[1] if c else None
        self.cache[path] = (time.time(), data)
        return data

    async def put(self, path: str, data):
        r = await self.http().put(f"{self.base}/{path}.json", content=json.dumps(data, ensure_ascii=False).encode("utf-8"),
                                  headers={"Content-Type": "application/json; charset=utf-8"})
        if r.status_code >= 400:
            raise RuntimeError(f"Firebase PUT {path} -> {r.status_code}: {r.text[:200]}")
        return r.json()

    def clear(self):
        self.cache.clear()


fb = Firebase(FIREBASE_DB_URL)

PATHS = {
    "contact": "formSubmissions/contact",
    "joinRequests": "formSubmissions/joinRequests",
    "contributions": "formSubmissions/contributions",
    "hire": "formSubmissions/hire",
    "reports": "formSubmissions/reports",
    "serviceRequests": "formSubmissions/serviceRequests",
}
LONG_FIELDS = re.compile(r"^(message|other_details|reason|description|additional|details|evidence)$")


async def submit_form(kind: str, data: dict, files=None) -> str:
    """সাইটের window.bcsSubmit() এর হুবহু বট-সংস্করণ। সফল হলে পুশ-কী ফেরত দেয়।"""
    path = PATHS[kind]
    o = {k: sstr(v, 5000 if LONG_FIELDS.match(k) else 300) for k, v in data.items()}
    o["createdAt"] = {".sv": "timestamp"}
    o["status"] = "new"
    key = push_id()
    files = (files or [])[:5]
    if files and kind in ("joinRequests", "reports"):
        try:
            await fb.put(f"submissionFiles/{kind}/{key}", files)
            o["fileCount"] = len(files)
        except Exception as e:
            log.warning("file upload rejected: %s", e)
            nf = "other_details" if kind == "joinRequests" else "additional"
            o[nf] = sstr((o.get(nf, "") or "") + " | [Attachments could not be uploaded - please ask the applicant to send them via Contact]", 5000)
    await fb.put(f"{path}/{key}", o)
    return key


async def submit_order(d: dict) -> str:
    items = [
        {"id": sstr(i["id"], 60), "name": sstr(i["name"], 150), "price": num(i["price"], 1e7), "qty": min(10, max(1, int(num(i["qty"], 10))))}
        for i in d["items"][:20]
    ]
    o = {
        "name": sstr(d["name"], 100), "phone": sstr(d["phone"], 20), "whatsapp": sstr(d["whatsapp"], 20),
        "address": sstr(d["address"], 300), "email": sstr(d["email"], 120),
        "method": d["method"] if d["method"] in ("bkash", "nagad", "rocket", "free") else "free",
        "total": num(d["total"], 1e8), "itemsText": sstr(d["itemsText"], 1500), "items": items,
        "createdAt": {".sv": "timestamp"}, "status": "pending",
    }
    key = push_id()
    await fb.put(f"orders/{key}", o)
    return key


# ---- সাইটের ডেটা লোডার (সাইটের মতোই ক্লিন করা) ----
async def get_team():
    out = []
    for m in to_list(await fb.get("teamMembers")):
        if not sstr(m.get("name"), 100):
            continue
        c = m.get("contact") if isinstance(m.get("contact"), dict) else {}
        out.append({
            "id": m["id"], "role": m.get("role") if m.get("role") in ROLE_ORDER else "member",
            "name": sstr(m.get("name"), 100), "code": sstr(m.get("code"), 100), "photo": m.get("photo") or "",
            "about": sstr(m.get("about"), 3000), "short": sstr(m.get("short"), 500), "quote": sstr(m.get("quote"), 500),
            "memberId": sstr(m.get("memberId"), 60), "verified": m.get("verified") is True,
            "skills": as_list(m.get("skills")), "achievements": as_list(m.get("achievements")),
            "contact": {k: sstr(c.get(k), 300) for k in ("whatsapp", "telegram", "facebook", "website")},
        })
    return out


async def get_services():
    return [
        {"id": m["id"], "name": sstr(m.get("name"), 100), "desc": sstr(m.get("desc"), 3000), "short": sstr(m.get("short"), 200),
         "details": sstr(m.get("details"), 4000), "price": sstr(str(m.get("price", "")) if m.get("price") is not None else "", 30), "img": m.get("img") or ""}
        for m in to_list(await fb.get("services")) if sstr(m.get("name"), 100)
    ]


def _shop_item(m):
    return {
        "id": m["id"], "name": sstr(m.get("name"), 120), "desc": sstr(m.get("desc"), 1500), "details": sstr(m.get("details"), 4000),
        "img": m.get("img") or "", "category": m.get("category") or "courses", "price": num(m.get("price"), 1e7),
        "oldPrice": num(m.get("oldPrice"), 1e7), "rating": min(5, num(m.get("rating"), 5)), "reviews": sstr(str(m.get("reviews", "") or ""), 12),
        "lessons": int(num(m.get("lessons"), 1000)), "duration": sstr(str(m.get("duration", "") or ""), 20),
    }


async def get_courses():
    return [_shop_item(m) for m in to_list(await fb.get("courses")) if sstr(m.get("name"), 120)]


async def get_products():
    out = []
    for m in to_list(await fb.get("products")):
        if not sstr(m.get("name"), 120):
            continue
        it = _shop_item(m)
        it["category"] = m.get("category") if m.get("category") in ("tools", "ebooks", "experts") else "tools"
        out.append(it)
    return out


async def get_resources():
    out = []
    for m in to_list(await fb.get("resources")):
        if sstr(m.get("title"), 150):
            out.append({"id": m["id"], "kind": m.get("kind") if m.get("kind") in [k[0] for k in KINDS] else "guides",
                        "title": sstr(m.get("title"), 150), "desc": sstr(m.get("desc"), 500), "url": http_url(m.get("url"))})
    return out


async def get_projects():
    return [
        {"id": m["id"], "title": sstr(m.get("title"), 150), "desc": sstr(m.get("desc"), 500), "details": sstr(m.get("details"), 3000),
         "img": m.get("img") or "", "url": http_url(m.get("url"))}
        for m in to_list(await fb.get("projects")) if sstr(m.get("title"), 150)
    ]


async def get_pay():
    p = await fb.get("publicSettings/payment")
    p = p if isinstance(p, dict) else {}
    return {k: sstr(p.get(k), 300 if k == "note" else 30) for k in ("bkash", "nagad", "rocket", "note")}


async def get_public():
    p = await fb.get("publicSettings")
    return p if isinstance(p, dict) else {}


async def get_content():
    c = await fb.get("siteContent")
    return c if isinstance(c, dict) else {}


async def ctext(key: str) -> str:
    """siteContent-এ Admin যে টেক্সট বদলেছে সেটা, না থাকলে ডিফল্ট।"""
    v = sstr((await get_content()).get(key), 3000)
    return v or CONTENT_DEFAULTS.get(key, "")


async def all_shop_items():
    return (await get_courses()) + (await get_products())


async def item_by_id(i: str):
    for x in await all_shop_items():
        if x["id"] == i:
            return x
    return None


# ==========================================================================
#  💬 মেসেজ পাঠানোর হেল্পার + কিবোর্ড
# ==========================================================================
MENU = [
    ("🏠 Home", "home"), ("ℹ️ About Us", "about"),
    ("👥 Our Team", "team"), ("🛠 Services", "services"),
    ("🎓 Courses & Shop", "courses"), ("🧰 Tools Store", "store"),
    ("⚙️ How We Work", "work"), ("🔍 Thread Scanner", "scan"),
    ("📚 Research & Projects", "research"), ("🤝 Join Our Team", "join"),
    ("💼 Hire a Member", "hire"), ("🚨 Report a Case", "report"),
    ("📩 Contact Us", "contact"), ("🛒 My Cart", "cart"),
    ("🌐 Follow Us", "follow"), ("❓ Help", "help"),
]
LABEL2ACT = {label: act for label, act in MENU}


def main_keyboard() -> ReplyKeyboardMarkup:
    rows = [[MENU[i][0], MENU[i + 1][0]] for i in range(0, len(MENU), 2)]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True, input_field_placeholder="মেনু থেকে বেছে নিন 👇")


def rows_of(buttons, n=2):
    return [buttons[i:i + n] for i in range(0, len(buttons), n)]


def back_row(act="home", label="⬅️ Back"):
    return [Btn(label, callback_data=f"go:{act}")]


def pager(prefix: str, page: int, total: int):
    pages = max(1, (total + PAGE - 1) // PAGE)
    if pages <= 1:
        return []
    row = []
    if page > 0:
        row.append(Btn("◀️ Prev", callback_data=f"{prefix}:{page - 1}"))
    row.append(Btn(f"{page + 1}/{pages}", callback_data="noop"))
    if page < pages - 1:
        row.append(Btn("Next ▶️", callback_data=f"{prefix}:{page + 1}"))
    return [row]


async def _delete(msg):
    try:
        if msg:
            await msg.delete()
    except TelegramError:
        pass


async def show(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str, kb=None, photo=None):
    """বাটন ক্লিক হলে বিদ্যমান মেসেজ এডিট করে (দ্রুত ও পরিষ্কার), না হলে নতুন মেসেজ পাঠায়।"""
    q = update.callback_query
    chat_id = update.effective_chat.id
    text = safe_cut(text, 4000)
    src = photo_src(photo)
    if src:
        try:
            if len(text) <= 1000:
                await ctx.bot.send_photo(chat_id, src, caption=text, parse_mode=HTML, reply_markup=kb)
            else:
                await ctx.bot.send_photo(chat_id, src)
                await ctx.bot.send_message(chat_id, text, parse_mode=HTML, reply_markup=kb, disable_web_page_preview=True)
            if q:
                await _delete(q.message)
            return
        except TelegramError as e:
            log.info("photo send failed (%s) — text fallback", e)
    if q and q.message:
        msg = q.message
        if not getattr(msg, "photo", None) and getattr(msg, "text", None) is not None:
            try:
                await q.edit_message_text(text, parse_mode=HTML, reply_markup=kb, disable_web_page_preview=True)
                return
            except BadRequest as e:
                if "not modified" in str(e).lower():
                    return
                log.info("edit failed (%s) — resend", e)
        await _delete(msg)
    await ctx.bot.send_message(chat_id, text, parse_mode=HTML, reply_markup=kb, disable_web_page_preview=True)


def tg_user(u) -> str:
    return f"{u.full_name} (@{u.username or '-'}, id {u.id})"


def cart_get(ctx) -> dict:
    c = ctx.user_data.get("cart")
    if not isinstance(c, dict):
        c = {}
        ctx.user_data["cart"] = c
    return c


async def cart_count(ctx) -> int:
    c = cart_get(ctx)
    if not c:
        return 0
    ids = {x["id"] for x in await all_shop_items()}
    return sum(q for k, q in c.items() if k in ids)


# ==========================================================================
#  🏠 Home / ℹ️ About / ⚙️ Work
# ==========================================================================
async def act_start(update, ctx):
    u = update.effective_user
    await ctx.bot.send_message(
        update.effective_chat.id,
        f"👋 <b>স্বাগতম, {esc(u.first_name)}!</b>\n\n🛡 <b>{SITE_NAME} (BCS)</b>-এর অফিসিয়াল বটে আপনাকে স্বাগতম।\n"
        "নিচের মেনু থেকে যেকোনো অপশন বেছে নিন — ওয়েবসাইটের সব ফিচার এখানেই পাবেন।",
        parse_mode=HTML, reply_markup=main_keyboard(),
    )
    await act_home(update, ctx)


async def act_home(update, ctx):
    desc = await ctext("home_desc")
    text = (
        f"🛡 <b>{SITE_NAME}</b>\n\n"
        "<b>WE PROTECT WHAT YOU CAN’T SEE!</b>\n\n"
        f"{esc(desc)}\n\n"
        "🟢 SYSTEM STATUS: <b>OPERATIONAL</b>\n\n"
        + "\n".join(f"• {esc(s)}" for s in HOME_SERVICES)
    )
    kb = Kb([
        [Btn("👥 Our Team", callback_data="go:team"), Btn("⚙️ See How We Work", callback_data="go:work")],
        [Btn("🛠 Services", callback_data="go:services"), Btn("🎓 Courses", callback_data="go:courses")],
        [Btn("🔍 Thread Scanner", callback_data="go:scan"), Btn("📩 Contact Us", callback_data="go:contact")],
    ])
    await show(update, ctx, text, kb)


async def act_about(update, ctx, key=None):
    if not key:
        btns = [Btn(label, callback_data=f"ab:{k}") for k, label in ABOUT_ORDER]
        rows = rows_of(btns, 2)
        rows.append([Btn("🤝 Join Our Team", callback_data="go:join"), Btn("📩 Contact", callback_data="go:contact")])
        await show(update, ctx, f"ℹ️ <b>ABOUT US</b>\n<b>{SITE_NAME.upper()}</b>\n<i>LEARN • RESEARCH • DEFEND • PROTECT</i>\n\nযেকোনো বিষয় বেছে নিন 👇", Kb(rows))
        return
    if key not in ABOUT_SECTIONS:
        return
    text = ABOUT_SECTIONS[key]
    content = await get_content()
    for k, default in CONTENT_DEFAULTS.items():
        ov = sstr(content.get(k), 3000)
        if ov and esc(default) in text:
            text = text.replace(esc(default), esc(ov))
    keys = [k for k, _ in ABOUT_ORDER]
    i = keys.index(key)
    nav = []
    if i > 0:
        nav.append(Btn("◀️ " + ABOUT_ORDER[i - 1][1].split(" ", 1)[1][:14], callback_data=f"ab:{keys[i - 1]}"))
    if i < len(keys) - 1:
        nav.append(Btn(ABOUT_ORDER[i + 1][1].split(" ", 1)[1][:14] + " ▶️", callback_data=f"ab:{keys[i + 1]}"))
    rows = [nav] if nav else []
    if key == "commit":
        rows.append([Btn("🤝 Join Our Team", callback_data="go:join"), Btn("📩 Contact Us", callback_data="go:contact")])
    rows.append([Btn("📋 About Menu", callback_data="go:about")])
    await show(update, ctx, text, Kb(rows))


async def act_work(update, ctx):
    sub = await ctext("work_sub")
    lines = [f"⚙️ <b>SEE HOW WE WORK</b>\n<i>{esc(sub)}</i>\n\n<b>Our Workflow</b> — A structured process to achieve our mission\n"]
    for i in range(1, 7):
        a, b, d = await ctext(f"work_{i}_a"), await ctext(f"work_{i}_b"), await ctext(f"work_{i}_d")
        lines.append(f"\n{WORK_ICONS[i - 1]} <b>0{i}. {esc(a)} {esc(b)}</b>\n{esc(d)}")
    lines.append("\n\n💚 <b>Together We Make A Difference</b>")
    kb = Kb([[Btn("🤝 Join Our Team →", callback_data="go:join")], back_row("home", "🏠 Home")])
    await show(update, ctx, "".join(lines), kb)


# ==========================================================================
#  👥 Team
# ==========================================================================
async def act_team(update, ctx, page=0):
    team = await get_team()
    if not team:
        await show(update, ctx, "👥 <b>OUR TEAM</b>\n\nএখনো কোনো সদস্য যোগ করা হয়নি।", Kb([back_row()]))
        return
    team.sort(key=lambda m: ROLE_ORDER.index(m["role"]))
    chunk = team[page * PAGE: page * PAGE + PAGE]
    btns = [[Btn(f"{ROLE_EMOJI[m['role']]} {clip(m['name'], 28)} — {ROLE_LABEL[m['role']].split(' ')[0]}", callback_data=f"tm:{m['id']}")] for m in chunk]
    btns += pager("tl", page, len(team))
    btns.append([Btn("🤝 Join Our Team", callback_data="go:join"), Btn("🏠 Home", callback_data="go:home")])
    await show(update, ctx, "👥 <b>OUR TEAM</b>\n<i>A skilled and dedicated team working together for a safer digital world.</i>\n\nসদস্যের প্রোফাইল দেখতে ক্লিক করুন 👇", Kb(btns))


def contact_buttons(c: dict):
    out = []
    wa = re.sub(r"\D", "", c.get("whatsapp", ""))
    if len(wa) >= 8:
        out.append(Btn("🟢 WhatsApp", url=f"https://wa.me/{wa}"))
    tg = re.sub(r"^https?://t\.me/", "", c.get("telegram", "").lstrip("@"), flags=re.I)
    if re.fullmatch(r"\w{3,}", tg or ""):
        out.append(Btn("✈️ Telegram", url=f"https://t.me/{tg}"))
    if http_url(c.get("facebook")):
        out.append(Btn("📘 Facebook", url=c["facebook"]))
    if http_url(c.get("website")):
        out.append(Btn("🌐 Website", url=c["website"]))
    return out


async def act_team_profile(update, ctx, mid: str):
    m = next((x for x in await get_team() if x["id"] == mid), None)
    if not m:
        await show(update, ctx, "😕 সদস্যকে খুঁজে পাওয়া যায়নি।", Kb([back_row("team", "⬅️ Our Team")]))
        return
    t = [f"{ROLE_EMOJI[m['role']]} <b>{esc(m['name'])}</b>" + ("  ✅ <b>Verified</b>" if m["verified"] else ""),
         f"🏷 <i>{esc(ROLE_LABEL[m['role']])}</i>"]
    if m["code"]:
        t.append(f"🕶 Code Name: <b>{esc(m['code'])}</b>")
    if m["memberId"]:
        t.append(f"🆔 Member ID: <b>{esc(m['memberId'])}</b>")
    t.append("")
    t.append("<b>About Me</b>\n" + (esc(m["about"] or m["short"]) or "<i>Coming soon…</i>"))
    if m["skills"]:
        t.append("\n<b>Expertise</b>\n" + "\n".join(f"✔ {esc(s)}" for s in m["skills"][:12]))
    if m["achievements"]:
        t.append("\n<b>Achievements</b>\n" + "\n".join(f"🏆 {esc(s)}" for s in m["achievements"][:12]))
    if m["quote"]:
        t.append(f"\n<i>“{esc(m['quote'])}”</i>\n— {esc(m['code'] or m['name'])}")
    rows = rows_of(contact_buttons(m["contact"]), 2)
    rows.append([Btn("💼 Hire This Member", callback_data=f"hf:{m['id']}")])
    rows.append([Btn("⬅️ Our Team", callback_data="go:team")])
    await show(update, ctx, "\n".join(t), Kb(rows), photo=m["photo"])


# ==========================================================================
#  🛠 Services
# ==========================================================================
def price_text(p: str) -> str:
    p = (p or "").strip()
    if not p:
        return "Contact for price"
    return taka(p) if re.fullmatch(r"\d+(\.\d+)?", p) else p


async def act_services(update, ctx, page=0):
    sv = await get_services()
    text = "🛠 <b>OUR SERVICES</b>\n<i>Professional Cybersecurity &amp; Ethical Hacking Services for a Safer Digital World.</i>"
    if not sv:
        text += "\n\nএখনো কোনো সার্ভিস যোগ করা হয়নি।"
    else:
        text += "\n\nবিস্তারিত দেখতে সার্ভিস বেছে নিন 👇"
    rows = [[Btn(f"🛡 {clip(s['name'], 30)} • {clip(price_text(s['price']), 14)}", callback_data=f"sv:{s['id']}")] for s in sv[page * PAGE: page * PAGE + PAGE]]
    rows += pager("sl", page, len(sv))
    rows.append([Btn("🎯 Need a Custom Service? Contact us", callback_data="go:contact")])
    rows.append(back_row("home", "🏠 Home"))
    await show(update, ctx, text, Kb(rows))


async def act_service_detail(update, ctx, sid: str):
    s = next((x for x in await get_services() if x["id"] == sid), None)
    if not s:
        await show(update, ctx, "😕 সার্ভিসটি পাওয়া যায়নি।", Kb([back_row("services", "⬅️ Services")]))
        return
    t = [f"🛡 <b>{esc(s['name'])}</b>", f"💰 <b>{esc(price_text(s['price']))}</b>"]
    if s["short"]:
        t.append(f"\n<b>{esc(s['short'])}</b>")
    if s["desc"]:
        t.append("\n" + esc(s["desc"]))
    if s["details"]:
        t.append("\n" + esc(s["details"]))
    t.append("\n<i>Security testing is performed only on systems you own or have explicit written permission to test.</i>")
    kb = Kb([[Btn("📝 Request This Service →", callback_data=f"sr:{s['id']}")], [Btn("⬅️ Services", callback_data="go:services")]])
    await show(update, ctx, "\n".join(t), kb, photo=s["img"])


# ==========================================================================
#  🎓 Courses & 🧰 Tools Store (+ 🛒 Cart)
# ==========================================================================
def match_course(c, f: str, q: str) -> bool:
    if q and q.lower() not in (c["name"] + " " + c["desc"]).lower():
        return False
    return c["price"] == 0 if f == "free" else (c["price"] > 0 if f == "premium" else True)


def item_btn_text(c) -> str:
    tag = "👑" if c["price"] > 0 else "🎁"
    price = taka(c["price"]) if c["price"] > 0 else "FREE"
    return f"{tag} {clip(c['name'], 34)} • {price}"


async def act_courses(update, ctx, f="all", page=0):
    q = ctx.user_data.get("cq", "")
    items = [c for c in await get_courses() if c["category"] == "courses" and match_course(c, f, q)]
    n = await cart_count(ctx)
    text = "🎓 <b>COURSES &amp; SHOP</b>" + (f"\n🔎 সার্চ: <b>{esc(q)}</b>" if q else "") + ("\n\nকোনো কোর্স পাওয়া যায়নি।" if not items else "\n\nকোর্স বেছে নিন 👇")
    chips = [Btn(("• " if f == k else "") + lbl, callback_data=f"cl:{k}:0") for k, lbl in (("all", "All"), ("free", "🎁 Free"), ("premium", "👑 Premium"))]
    rows = [chips]
    rows += [[Btn(item_btn_text(c), callback_data=f"cd:{c['id']}:1")] for c in items[page * PAGE: page * PAGE + PAGE]]
    rows += pager(f"cl:{f}", page, len(items))
    rows.append([Btn("🔎 Search", callback_data="sq:c")] + ([Btn("✖ Clear", callback_data="sqx:c")] if q else []) + [Btn(f"🛒 Cart ({n})", callback_data="go:cart")])
    rows.append([Btn("🧰 Tools Store", callback_data="go:store"), Btn("🏠 Home", callback_data="go:home")])
    await show(update, ctx, text, Kb(rows))


async def act_store(update, ctx, cat="all", page=0):
    q = ctx.user_data.get("sq", "")
    items = [p for p in await get_products() if (cat == "all" or p["category"] == cat) and (not q or q.lower() in (p["name"] + " " + p["desc"]).lower())]
    n = await cart_count(ctx)
    text = "🧰 <b>TOOLS STORE</b>\n<i>Cyber Security Tools • Digital Books &amp; E-Books • Expert Resources</i>" + (f"\n🔎 সার্চ: <b>{esc(q)}</b>" if q else "")
    text += "\n\nপ্রোডাক্ট বেছে নিন 👇" if items else "\n\nকোনো প্রোডাক্ট পাওয়া যায়নি।"
    rows = rows_of([Btn(("• " if cat == k else "") + lbl, callback_data=f"pl:{k}:0") for k, lbl in PRODUCT_CATS], 2)
    rows += [[Btn(f"{item_btn_text(c)}", callback_data=f"cd:{c['id']}:1")] for c in items[page * PAGE: page * PAGE + PAGE]]
    rows += pager(f"pl:{cat}", page, len(items))
    rows.append([Btn("🔎 Search", callback_data="sq:s")] + ([Btn("✖ Clear", callback_data="sqx:s")] if q else []) + [Btn(f"🛒 Cart ({n})", callback_data="go:cart")])
    rows.append([Btn("🎓 Courses", callback_data="go:courses"), Btn("🏠 Home", callback_data="go:home")])
    await show(update, ctx, text, Kb(rows))


async def act_item_detail(update, ctx, iid: str, qty: int = 1):
    c = await item_by_id(iid)
    if not c:
        await show(update, ctx, "😕 আইটেমটি পাওয়া যায়নি।", Kb([back_row("courses", "⬅️ Back")]))
        return
    qty = max(1, min(10, qty))
    pr = c["price"] > 0
    t = [f"{'👑' if pr else '🎁'} <b>{esc(c['name'])}</b>  <code>{'PREMIUM' if pr else 'FREE'}</code>"]
    if c["category"] in CAT_LABEL:
        t.append(f"🏷 {CAT_LABEL[c['category']]}")
    price = "<b>" + (taka(c["price"]) if pr else "FREE") + "</b>"
    if pr and c["oldPrice"] > c["price"]:
        price += f"  <s>{taka(c['oldPrice'])}</s>  🏷 Save {round((1 - c['price'] / c['oldPrice']) * 100)}%"
    t.append("💰 " + price)
    meta = []
    if c["lessons"]:
        meta.append(f"▶ {c['lessons']} Lessons")
    if c["duration"]:
        meta.append(f"◷ {esc(c['duration'])}")
    if meta:
        t.append("  ".join(meta))
    if c["rating"] > 0:
        t.append(f"{stars(c['rating'])}  {c['rating']:g}/5" + (f" ({esc(c['reviews'])}+ Reviews)" if c["reviews"] else ""))
    body = c["details"] or c["desc"]
    if body:
        t.append("\n" + esc(body))
    back = "go:store" if c["category"] in CAT_LABEL else "go:courses"
    kb = Kb([
        [Btn("➖", callback_data=f"cd:{iid}:{max(1, qty - 1)}"), Btn(f"Quantity: {qty}", callback_data="noop"), Btn("➕", callback_data=f"cd:{iid}:{min(10, qty + 1)}")],
        [Btn("🛒 Add to Cart", callback_data=f"ad:{iid}:{qty}"), Btn("⚡ Buy Now", callback_data=f"bn:{iid}:{qty}")],
        [Btn("⬅️ Back", callback_data=back), Btn(f"🛒 Cart ({await cart_count(ctx)})", callback_data="go:cart")],
    ])
    await show(update, ctx, "\n".join(t), kb, photo=c["img"])


async def act_cart(update, ctx):
    cart = cart_get(ctx)
    items = {x["id"]: x for x in await all_shop_items()}
    for k in [k for k in cart if k not in items or not cart[k] > 0]:
        del cart[k]
    if not cart:
        await show(update, ctx, "🛒 <b>Your Cart</b>\n\nআপনার কার্ট খালি।", Kb([[Btn("🎓 Courses", callback_data="go:courses"), Btn("🧰 Tools Store", callback_data="go:store")]]))
        return
    total, lines, rows = 0, [], []
    for k, q in cart.items():
        it = items[k]
        total += it["price"] * q
        lines.append(f"• <b>{esc(it['name'])}</b>\n   {taka(it['price']) if it['price'] else 'FREE'} × {q}")
        rows.append([Btn("➖", callback_data=f"cq:{k}:-1"), Btn(clip(it["name"], 18), callback_data="noop"), Btn("➕", callback_data=f"cq:{k}:1"), Btn("✕", callback_data=f"cx:{k}")])
    text = "🛒 <b>Your Cart</b>\n\n" + "\n".join(lines) + f"\n\n<b>Total: {taka(total) if total else 'FREE'}</b>"
    rows.append([Btn("✅ Checkout »", callback_data="co")])
    rows.append([Btn("🗑 Clear Cart", callback_data="cc"), Btn("🎓 Continue Shopping", callback_data="go:courses")])
    await show(update, ctx, text, Kb(rows))


# ==========================================================================
#  📚 Research & Projects
# ==========================================================================
async def act_research(update, ctx):
    rows = rows_of([Btn(lbl, callback_data=f"rk:{k}:0") for k, lbl, _ in KINDS], 2)
    rows.append([Btn("🚀 Projects", callback_data="pjl:0")])
    rows.append([Btn("📤 Submit Resource / Project", callback_data="ct")])
    rows.append(back_row("home", "🏠 Home"))
    await show(update, ctx, "📚 <b>RESOURCES &amp; PROJECTS</b>\n<i>Security guides, tools, e-books, cheatsheets and community projects.</i>\n\nক্যাটাগরি বেছে নিন 👇", Kb(rows))


async def act_resource_kind(update, ctx, kind: str, page=0):
    meta = next((k for k in KINDS if k[0] == kind), None)
    if not meta:
        return
    items = [r for r in await get_resources() if r["kind"] == kind]
    t = [f"{meta[1]}\n"]
    if not items:
        t.append("এই ক্যাটাগরিতে এখনো কিছু যোগ করা হয়নি।")
    for r in items[page * PAGE: page * PAGE + PAGE]:
        line = f"• <b>{esc(r['title'])}</b>"
        if r["desc"]:
            line += f"\n  {esc(r['desc'])}"
        if r["url"]:
            line += f"\n  👉 <a href=\"{esc(r['url'])}\">View / Download</a>"
        t.append(line)
    rows = pager(f"rk:{kind}", page, len(items))
    rows.append([Btn("⬅️ Resources", callback_data="go:research")])
    await show(update, ctx, "\n\n".join(t), Kb(rows))


async def act_projects(update, ctx, page=0):
    items = await get_projects()
    text = "🚀 <b>PROJECTS</b>\n\n" + ("প্রজেক্ট বেছে নিন 👇" if items else "এখনো কোনো প্রজেক্ট যোগ করা হয়নি।")
    rows = [[Btn(f"🚀 {clip(p['title'], 40)}", callback_data=f"pj:{p['id']}")] for p in items[page * PAGE: page * PAGE + PAGE]]
    rows += pager("pjl", page, len(items))
    rows.append([Btn("⬅️ Resources", callback_data="go:research")])
    await show(update, ctx, text, Kb(rows))


async def act_project_detail(update, ctx, pid: str):
    p = next((x for x in await get_projects() if x["id"] == pid), None)
    if not p:
        await show(update, ctx, "😕 প্রজেক্ট পাওয়া যায়নি।", Kb([back_row("research", "⬅️ Back")]))
        return
    text = f"🚀 <b>{esc(p['title'])}</b>\n\n{esc(p['details'] or p['desc'] or 'Details will be added soon.')}"
    rows = [[Btn("🔗 Open Project", url=p["url"])]] if p["url"] else []
    rows.append([Btn("⬅️ Projects", callback_data="pjl:0")])
    await show(update, ctx, text, Kb(rows), photo=p["img"])


# ==========================================================================
#  📩 Contact info / 🌐 Follow / ❓ Help
# ==========================================================================
async def act_contact(update, ctx):
    pub = await get_public()
    c = pub.get("contact") if isinstance(pub.get("contact"), dict) else {}
    t = ["📩 <b>CONTACT US</b>\n<i>আমাদের সাথে যোগাযোগ করুন — মেসেজ পাঠান অথবা সরাসরি যোগাযোগ করুন।</i>\n"]
    if c.get("whatsapp"):
        t.append(f"🟢 WhatsApp: <code>{esc(c['whatsapp'])}</code>")
    if c.get("telegram"):
        t.append(f"✈️ Telegram: <code>{esc(c['telegram'])}</code>")
    if c.get("email"):
        t.append(f"📧 Email: <code>{esc(c['email'])}</code>")
    if c.get("address"):
        t.append(f"📍 {esc(c['address'])}" + (f"\n{esc(c['addressNote'])}" if c.get("addressNote") else ""))
    rows = rows_of(contact_buttons({k: sstr(c.get(k), 300) for k in ("whatsapp", "telegram", "facebook", "website")}), 2)
    rows.append([Btn("✉️ Send Message", callback_data="f:contact")])
    rows.append(back_row("home", "🏠 Home"))
    await show(update, ctx, "\n".join(t), Kb(rows))


async def act_follow(update, ctx):
    pub = await get_public()
    soc = dict(DEFAULT_SOCIAL)
    if isinstance(pub.get("social"), dict):
        for k, v in pub["social"].items():
            if isinstance(v, str) and http_url(v):
                soc[k.lower()] = v
    icons = {"discord": "💬", "youtube": "▶️", "github": "💻", "facebook": "📘", "x": "✖️", "twitter": "🐦", "instagram": "📸", "telegram": "✈️"}
    btns = [Btn(f"{icons.get(k, '🔗')} {k.capitalize()}", url=v) for k, v in soc.items() if http_url(v)]
    rows = rows_of(btns, 2)
    rows.append(back_row("home", "🏠 Home"))
    await show(update, ctx, "🌐 <b>FOLLOW US</b>\n\nআমাদের কমিউনিটির সাথে যুক্ত থাকুন 👇\n\n💚 <i>Together for a Safer Digital Bangladesh</i>", Kb(rows))


async def act_help(update, ctx):
    text = (
        "❓ <b>সাহায্য / Help</b>\n\n"
        "নিচের মেনু বাটন থেকে সবকিছু ব্যবহার করুন:\n"
        "🏠 Home • ℹ️ About • 👥 Team • 🛠 Services\n"
        "🎓 Courses • 🧰 Tools Store • 🛒 Cart\n"
        "⚙️ How We Work • 🔍 Thread Scanner\n"
        "📚 Research &amp; Projects\n"
        "🤝 Join • 💼 Hire • 🚨 Report • 📩 Contact\n\n"
        "<b>কমান্ড:</b> /start /menu /cancel /help\n\n"
        "🔍 যেকোনো লিংক সরাসরি পাঠালেও আমি তা স্ক্যান করে ঝুঁকি জানাব।\n"
        "❌ কোনো ফর্ম পূরণের মাঝখানে বন্ধ করতে /cancel লিখুন।"
    )
    await show(update, ctx, text, Kb([back_row("home", "🏠 Home")]))


# ==========================================================================
#  🔍 Thread Scanner (সাইটের analyze() এর হুবহু পাইথন সংস্করণ — শুধু URL বিশ্লেষণ)
# ==========================================================================
def analyze(raw: str, o: dict):
    F, score = [], 0

    def add(level, text, pts=0):
        nonlocal score
        F.append((level, text))
        score += pts

    s = raw.strip()
    if re.match(r"^(javascript|data|vbscript|file):", s, re.I):
        add("bad", "Dangerous URL scheme", 80)
    try:
        u = urlsplit(s if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I) else "https://" + s)
        h = (u.hostname or "").lower()
        port = u.port
    except ValueError:
        return None
    if not h:
        return None
    if u.scheme not in ("http", "https"):
        add("bad", f"Non-web protocol: {u.scheme}:", 40)
    try:
        pq = unquote(re.sub(r"%(?![0-9a-f]{2})", "", u.path + ("?" + u.query if u.query else ""), flags=re.I)).lower()
    except Exception:
        pq = (u.path + u.query).lower()

    if o.get("links"):
        if u.scheme == "http":
            add("warn", "Connection is not encrypted (HTTP)", 12)
        else:
            add("ok", "Uses HTTPS")
        if re.fullmatch(r"(bit\.ly|tinyurl\.com|t\.co|goo\.gl|ow\.ly|is\.gd|cutt\.ly|rb\.gy|shorturl\.at|tiny\.cc)", h):
            add("warn", "URL shortener hides the real destination", 25)
        if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", h) or ":" in h:
            add("bad", "Host is a raw IP address", 35)
        if "xn--" in h:
            add("bad", "Punycode domain (possible look-alike characters)", 35)
        if re.search(r"\.(zip|mov|tk|ml|ga|cf|gq|xyz|top|click|work|support|rest|country|kim)$", h):
            add("warn", "Domain uses a frequently abused extension", 18)
        at, hp = s.find("@"), s.find(h)
        if at > -1 and at < hp:
            add("bad", '"@" in URL can disguise the real host', 30)
        if len(h.split(".")) > 4:
            add("warn", "Unusually many subdomains", 15)
        if h.count("-") > 3:
            add("warn", "Many hyphens in domain name", 12)
        if re.search(r"[?&](url|redirect|redir|next|goto|link|target)=https?", "?" + u.query if u.query else "", re.I):
            add("warn", "Contains a redirect to another site", 20)

    if o.get("content"):
        kws = ["login", "verify", "secure", "account", "update", "password", "wallet", "giveaway", "prize", "claim", "otp", "bonus", "free-", "gift", "recover", "suspend"]
        hit = [k for k in kws if k in (h + pq)]
        if hit:
            add("bad" if len(hit) > 2 else "warn", "Phishing-style keywords: " + ", ".join(hit[:5]), min(30, len(hit) * 10))
        else:
            add("ok", "No phishing-style keywords found")
        for b in ("paypal", "bkash", "nagad", "rocket", "facebook", "google", "apple", "microsoft", "instagram", "whatsapp", "binance"):
            if b in h and not re.search(rf"(^|\.){b}\.(com|net|org|com\.bd)$", h):
                add("bad", f'Brand name "{b}" used on an unofficial domain', 30)

    if o.get("susp"):
        if re.search(r"\.(exe|apk|scr|bat|msi|jar|vbs|ps1|zip|rar|7z|dmg)(\?|$)", u.path, re.I):
            add("bad", "Links to a downloadable executable/archive file", 35)
        if port and port not in (80, 443):
            add("warn", f"Non-standard port {port}", 15)
        if len(s) > 120:
            add("warn", "Very long URL", 10)
        if len(re.findall(r"%[0-9a-f]{2}", s, re.I)) > 6:
            add("warn", "Heavy URL encoding (obfuscation)", 15)
        if not any(x[0] != "ok" for x in F):
            add("ok", "No suspicious structure detected")

    score = min(100, score)
    return {"sc": score, "lv": "HIGH" if score >= 60 else "MEDIUM" if score >= 25 else "LOW", "F": F, "host": h}


def scan_opts(ctx) -> dict:
    o = ctx.user_data.get("scan_opts")
    if not isinstance(o, dict):
        o = {"links": True, "content": True, "susp": True}
        ctx.user_data["scan_opts"] = o
    return o


async def act_scan(update, ctx):
    o = scan_opts(ctx)
    ctx.user_data["await"] = "scan"
    chk = lambda k, lbl: Btn(("✅ " if o[k] else "⬜ ") + lbl, callback_data=f"sc:{k}")
    text = (
        "🔍 <b>THREAD SCANNER</b>\n<i>Scan any thread, link or content for threats and risks.</i>\n\n"
        "👉 এখন যে লিংক / থ্রেড ইউআরএল স্ক্যান করতে চান সেটা <b>পাঠিয়ে দিন</b>।\n\n"
        "<b>Scan Options</b> (ক্লিক করে অন/অফ করুন):"
    )
    kb = Kb([[chk("links", "Check for Malicious Links")], [chk("content", "Analyze Content for Threats")], [chk("susp", "Detect Suspicious Activities")], back_row("home", "🏠 Home")])
    await show(update, ctx, text, kb)


async def do_scan(update, ctx, raw: str):
    o = scan_opts(ctx)
    msg = update.effective_message
    if not raw.strip() or len(raw) > 500:
        await msg.reply_text("⚠️ অনুগ্রহ করে একটি সঠিক লিংক দিন (সর্বোচ্চ ৫০০ অক্ষর)।")
        return
    if not any(o.values()):
        await msg.reply_text("⚠️ কমপক্ষে একটি স্ক্যান অপশন চালু করুন — /menu → 🔍 Thread Scanner")
        return
    await msg.chat.send_action(ChatAction.TYPING)
    r = analyze(raw, o)
    if not r:
        await msg.reply_text("❌ <b>Invalid URL</b>\nঅনুগ্রহ করে একটি সঠিক লিংক দিন।", parse_mode=HTML)
        return
    icon = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢"}[r["lv"]]
    mark = {"ok": "✔", "warn": "⚠", "bad": "✖"}
    lines = "\n".join(f"{mark[l]} {esc(t)}" for l, t in r["F"])
    text = (
        f"{icon} <b>Risk: {r['lv']} ({r['sc']}/100)</b>\n"
        f"🌐 Host: <code>{esc(r['host'])}</code>\n\n{lines}\n\n"
        "<i>URL-based analysis only: page content is not downloaded or visited. A low score is not a guarantee of safety.</i>"
    )
    await msg.reply_text(text, parse_mode=HTML, disable_web_page_preview=True,
                         reply_markup=Kb([[Btn("🔍 Scan Another", callback_data="go:scan"), Btn("🏠 Home", callback_data="go:home")]]))


# ==========================================================================
#  📝 ফর্ম ইঞ্জিন (Contact / Join / Hire / Report / Service Request / Contribute / Order)
# ==========================================================================
def S(k, q, t="text", **kw):
    d = {"k": k, "q": q, "t": t}
    d.update(kw)
    return d


OK_TERMS = "📜 আমি BCS-এর <b>শর্তাবলীতে</b> সম্মত।"
HIRE_SUBJECTS = ["Cybersecurity", "Web Development", "Programming", "Linux & System Administration", "Networking", "Research", "Other"]
HIRE_WORK = ["Project Based", "One-Time Task", "Long-Term Work", "Consultation", "Other"]
HIRE_BUDGET = ["Under ৳1,000", "৳1,000 – ৳3,000", "৳3,000 – ৳5,000", "৳5,000 – ৳10,000", "৳10,000+", "Negotiable"]
CASE_TYPES = ["Online Scam", "Phishing Attempt", "Fake Website", "Fake Social Media Account", "Account Security Issue",
              "Cyberbullying or Harassment", "Suspicious Online Activity", "Data Privacy Concern", "Other"]
CONTACT_SUBJECTS = ["General Inquiry", "Service Inquiry", "Course Inquiry", "Partnership", "Team Membership", "Technical Support", "Other"]


def order_steps(form):
    paid = form["meta"].get("total", 0) > 0
    steps = [
        S("name", "👤 আপনার <b>পূর্ণ নাম</b> লিখুন:", min=3, max=100),
        S("whatsapp", "🟢 আপনার <b>WhatsApp নম্বর</b> (01XXXXXXXXX):", "phone_order"),
        S("email", "📧 আপনার <b>ইমেইল</b>:", "email"),
        S("address", "📍 পূর্ণ <b>ঠিকানা</b> (গ্রাম/রোড, থানা, জেলা):", min=5, max=300),
    ]
    if paid:
        def pay_q(f):
            pay = f["meta"].get("pay", {})
            m = f["d"].get("method", "")
            info = (f"\n\n💳 আমাদের <b>{m.upper()}</b> নম্বর: <code>{esc(pay.get(m, ''))}</code>" if pay.get(m) else "") + (f"\n{esc(pay.get('note', ''))}" if pay.get("note") else "")
            return "📲 যে নম্বর থেকে টাকা পাঠাবেন সেটি লিখুন (01XXXXXXXXX):" + info
        steps.append(S("method", "💳 <b>Payment Method</b> বেছে নিন:", "choice", opts=["bkash", "nagad", "rocket"], labels=["bKash", "Nagad", "Rocket"]))
        steps.append(S("payNumber", pay_q, "phone_order"))
    steps.append(S("_ok", "📦 কনফার্ম করলে আমাদের টিম WhatsApp/ফোনে যোগাযোগ করে পেমেন্ট ও ডেলিভারি সম্পন্ন করবে।", "confirm", btn="✅ Confirm Order"))
    return steps


FORMS = {
    "contact": {"title": "📩 <b>Contact Us</b>", "steps": [
        S("name", "👤 আপনার <b>নাম</b> লিখুন:", min=2, max=100),
        S("email", "📧 আপনার <b>ইমেইল</b>:", "email"),
        S("phone", "📱 আপনার <b>মোবাইল নম্বর</b> (01XXXXXXXXX):", "phone"),
        S("subject", "📌 <b>বিষয়</b> বেছে নিন:", "choice", opts=CONTACT_SUBJECTS),
        S("message", "✍️ আপনার <b>মেসেজ</b> লিখুন (কমপক্ষে ১০ অক্ষর):", min=10, max=2000),
        S("_ok", OK_TERMS, "confirm"),
    ]},
    "join": {"title": "🤝 <b>Join Our Team</b>", "steps": [
        S("name", "👤 আপনার <b>পূর্ণ নাম</b>:", min=2, max=100),
        S("father", "👨 <b>পিতার নাম</b>:", min=2, max=100),
        S("mother", "👩 <b>মাতার নাম</b>:", min=2, max=100),
        S("phone", "📱 <b>মোবাইল নম্বর</b> (01XXXXXXXXX):", "phone"),
        S("email", "📧 <b>ইমেইল</b>:", "email"),
        S("doc", "🪪 <b>ID ডকুমেন্টের</b> ছবি বা PDF পাঠান (JPG/PNG/PDF, সর্বোচ্চ ৩ MB)। না দিতে চাইলে <b>Skip</b> চাপুন।", "files", max=1, pdf=True, label="ID document"),
        S("photo", "📸 আপনার নিজের <b>ছবি</b> পাঠান (JPG/PNG)। না দিতে চাইলে <b>Skip</b> চাপুন।", "files", max=1, label="Photo"),
        S("_ok", "✅ আমি নিশ্চিত করছি যে দেওয়া তথ্য সত্য এবং আমি <b>Bangladesh Cyber Spectre (BCS)</b>-এ যোগ দিতে চাই।", "confirm"),
    ]},
    "hire": {"title": "💼 <b>Hire a Member</b>", "steps": [
        S("subject", "📌 <b>Subject</b> বেছে নিন:", "choice", opts=HIRE_SUBJECTS),
        S("workType", "🧩 <b>Work Type</b> বেছে নিন:", "choice", opts=HIRE_WORK),
        S("name", "👤 আপনার <b>নাম</b>:", min=2, max=100),
        S("reason", "📝 কেন/কী কাজে হায়ার করতে চান? বিস্তারিত লিখুন (কমপক্ষে ১০ অক্ষর):", min=10, max=2000),
        S("mobile", "📱 <b>মোবাইল নম্বর</b> (01XXXXXXXXX):", "phone"),
        S("whatsapp", "🟢 <b>WhatsApp নম্বর</b> (ঐচ্ছিক — Skip করতে পারেন):", "phone", opt=True),
        S("email", "📧 <b>ইমেইল</b>:", "email"),
        S("budget", "💰 <b>Budget Range</b> বেছে নিন:", "choice", opts=HIRE_BUDGET),
        S("_ok", OK_TERMS, "confirm"),
    ]},
    "report": {"title": "🚨 <b>Report a Case</b>", "steps": [
        S("caseType", "📂 <b>Case Type</b> বেছে নিন:", "choice", opts=CASE_TYPES),
        S("description", "📝 ঘটনার <b>বিস্তারিত বিবরণ</b> লিখুন (কমপক্ষে ১০ অক্ষর):", min=10, max=3000),
        S("affectedLink", "🔗 আক্রান্ত/সন্দেহজনক <b>লিংক</b> (ঐচ্ছিক):", "url", opt=True),
        S("incidentTime", "🕒 ঘটনার <b>সময়</b> (ঐচ্ছিক)\nফরম্যাট: <code>2026-12-05 14:30</code>", "datetime", opt=True),
        S("name", "👤 আপনার <b>নাম</b>:", min=2, max=100),
        S("mobile", "📱 <b>মোবাইল নম্বর</b> (01XXXXXXXXX):", "phone"),
        S("additional", "➕ <b>অতিরিক্ত তথ্য</b> (ঐচ্ছিক):", opt=True, max=2000),
        S("evidence", "📎 <b>প্রমাণ</b> (স্ক্রিনশট/PDF) পাঠান — সর্বোচ্চ ৫টি। শেষ হলে <b>Done</b> চাপুন, না থাকলে <b>Skip</b>।", "files", max=5, pdf=True, label="Evidence"),
        S("_ok", "✅ আমি নিশ্চিত করছি তথ্য সত্য এবং বুঝি যে <b>মিথ্যা রিপোর্টে</b> ব্যবস্থা নেওয়া হতে পারে।", "confirm"),
    ]},
    "service": {"title": "📝 <b>Service Request</b>", "steps": [
        S("imageLink", "🖼 ছবির লিংক (ঐচ্ছিক — Skip করতে পারেন):", "url", opt=True),
        S("description", "📝 আপনার <b>রিকোয়েস্ট বিস্তারিত</b> লিখুন (কমপক্ষে ১০ অক্ষর):", min=10, max=2000),
        S("phone", "📱 আপনার <b>ফোন নম্বর</b>:", "phone_any"),
        S("email", "📧 আপনার <b>ইমেইল</b>:", "email"),
        S("_ok", "🔐 আমি নিশ্চিত করছি যে টেস্ট করা সিস্টেমটির <b>মালিক আমি</b> অথবা আমার <b>স্পষ্ট অনুমতি</b> আছে।", "confirm"),
    ]},
    "contrib": {"title": "📤 <b>Submit Resource / Project</b>", "steps": [
        S("name", "👤 আপনার <b>নাম</b>:", min=2, max=100),
        S("email", "📧 <b>ইমেইল</b>:", "email"),
        S("title", "🏷 Resource / Project এর <b>শিরোনাম</b>:", min=3, max=150),
        S("link", "🔗 লিংক (ঐচ্ছিক):", "url", opt=True),
        S("details", "📝 <b>বিস্তারিত</b> লিখুন (কমপক্ষে ১০ অক্ষর):", min=10, max=2000),
    ]},
    "order": {"title": "🛒 <b>Order Details</b>", "steps": order_steps},
}
LABELS = {
    "name": "Name", "email": "Email", "phone": "Phone", "subject": "Subject", "message": "Message", "father": "Father", "mother": "Mother",
    "workType": "Work Type", "reason": "Details", "mobile": "Mobile", "whatsapp": "WhatsApp", "budget": "Budget", "caseType": "Case Type",
    "description": "Description", "affectedLink": "Link", "incidentTime": "Incident Time", "additional": "Additional", "imageLink": "Image Link",
    "title": "Title", "link": "Link", "details": "Details", "address": "Address", "method": "Payment Method", "payNumber": "Pay From",
}
FORM_COOLDOWN_KEY = {"contact": "contact", "join": "joinRequests", "hire": "hire", "report": "reports", "service": "serviceRequests", "contrib": "contributions", "order": "order"}
FORM_FILES = {}          # {user_id: {step_key: [file dict, ...]}} — মেমরিতে (বড় ফাইল persistence-এ রাখা হয় না)
LAST_SUBMIT = {}         # {(user_id, kind): timestamp}


def steps_for(form):
    s = FORMS[form["type"]]["steps"]
    return s(form) if callable(s) else s


def files_of(uid):
    return FORM_FILES.setdefault(uid, {})


def parse_dt(v: str):
    v = v.strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M", "%Y-%m-%d"):
        try:
            return time.strptime(v, fmt)
        except ValueError:
            continue
    return None


def validate(st: dict, raw: str):
    """ইনপুট যাচাই করে। (ok, value_or_error_message)"""
    t, v = st["t"], raw.strip()
    if t == "text":
        mn = st.get("min", 1)
        if len(v) < mn:
            return False, f"⚠️ কমপক্ষে {mn} অক্ষর লিখুন।"
        return True, v[: st.get("max", 300)]
    if t == "email":
        return (True, v[:120]) if EMAIL_RE.match(v) and len(v) <= 120 else (False, "⚠️ সঠিক ইমেইল দিন (যেমন you@example.com)।")
    if t in ("phone", "phone_order"):
        v = re.sub(r"[\s-]", "", v)
        rx = BD_ORDER_RE if t == "phone_order" else BD_RE
        return (True, v) if rx.match(v) else (False, "⚠️ সঠিক বাংলাদেশি মোবাইল নম্বর দিন (01XXXXXXXXX)।")
    if t == "phone_any":
        digits = re.sub(r"\D", "", v)
        ok = re.fullmatch(r"\+?[\d\s()-]+", v) and 7 <= len(digits) <= 15
        return (True, v[:30]) if ok else (False, "⚠️ সঠিক ফোন নম্বর দিন (৭–১৫ ডিজিট)।")
    if t == "url":
        return (True, v[:300]) if LINK_RE.match(v) else (False, "⚠️ লিংক অবশ্যই http:// বা https:// দিয়ে শুরু হতে হবে।")
    if t == "datetime":
        tm = parse_dt(v)
        if not tm:
            return False, "⚠️ ফরম্যাট ঠিক নেই। উদাহরণ: <code>2026-12-05 14:30</code>"
        if time.mktime(tm) > time.time() + 60:
            return False, "⚠️ সময় ভবিষ্যতের হতে পারবে না।"
        return True, time.strftime("%Y-%m-%dT%H:%M", tm)
    if t == "choice":
        opts = st["opts"]
        for i, o in enumerate(opts):
            if v.lower() == o.lower() or v.lower() == (st.get("labels") or opts)[i].lower():
                return True, o
        return False, "⚠️ অনুগ্রহ করে নিচের বাটন থেকে বেছে নিন।"
    return False, "⚠️ বাটন ব্যবহার করুন।"


def cooldown_left(uid, kind) -> int:
    return max(0, int(COOLDOWN - (time.time() - LAST_SUBMIT.get((uid, kind), 0))))


async def start_form(update, ctx, ftype: str, meta=None):
    uid = update.effective_user.id
    left = cooldown_left(uid, FORM_COOLDOWN_KEY[ftype])
    if left:
        await ctx.bot.send_message(update.effective_chat.id, f"⏳ অনুগ্রহ করে আরও {left} সেকেন্ড পর আবার চেষ্টা করুন।")
        return
    ctx.user_data["form"] = {"type": ftype, "i": 0, "d": {}, "meta": meta or {}}
    ctx.user_data["await"] = None
    FORM_FILES.pop(uid, None)
    await ask(update, ctx)


async def ask(update, ctx):
    form = ctx.user_data.get("form")
    if not form:
        return
    steps = steps_for(form)
    if form["i"] >= len(steps):
        await form_summary(update, ctx)
        return
    st, i, n = steps[form["i"]], form["i"], len(steps)
    q = st["q"](form) if callable(st["q"]) else st["q"]
    head = f"{FORMS[form['type']]['title']}  <i>• ধাপ {i + 1}/{n}</i>\n\n"
    rows = []
    if st["t"] == "choice":
        labels = st.get("labels") or st["opts"]
        rows += rows_of([Btn(l, callback_data=f"fm:o:{i}:{j}") for j, l in enumerate(labels)], 2)
    elif st["t"] == "confirm":
        rows.append([Btn(st.get("btn", "✅ আমি সম্মত"), callback_data=f"fm:ok:{i}")])
    elif st["t"] == "files":
        got = len(files_of(update.effective_user.id).get(st["k"], []))
        if got:
            rows.append([Btn(f"✅ Done ({got})", callback_data=f"fm:next:{i}")])
        else:
            rows.append([Btn("⏭ Skip", callback_data=f"fm:skip:{i}")])
    if st.get("opt"):
        rows.append([Btn("⏭ Skip", callback_data=f"fm:skip:{i}")])
    nav = ([Btn("⬅️ Back", callback_data=f"fm:back:{i}")] if i > 0 else []) + [Btn("❌ Cancel", callback_data="fm:cancel:0")]
    rows.append(nav)
    await show(update, ctx, head + q, Kb(rows))


def display_value(st, form, uid):
    if st["t"] == "files":
        fl = files_of(uid).get(st["k"], [])
        return ", ".join(f["name"] for f in fl) if fl else "—"
    v = form["d"].get(st["k"], "")
    if st["t"] == "choice":
        opts = st["opts"]
        if v in opts:
            return (st.get("labels") or opts)[opts.index(v)]
    return v or "—"


async def form_summary(update, ctx):
    form = ctx.user_data["form"]
    uid = update.effective_user.id
    lines = [f"{FORMS[form['type']]['title']}\n\n📋 <b>তথ্য যাচাই করুন:</b>\n"]
    if form["type"] == "service":
        lines.append(f"🛡 Service: <b>{esc(form['meta'].get('name', ''))}</b>")
    if form["type"] == "order":
        lines.append(esc(form["meta"].get("itemsText", "").replace("; ", "\n")) + f"\n<b>Total: {taka(form['meta']['total']) if form['meta'].get('total') else 'FREE'}</b>\n")
    for st in steps_for(form):
        if st["t"] == "confirm":
            continue
        lines.append(f"<b>{esc(st.get('label') or LABELS.get(st['k'], st['k']))}:</b> {esc(clip(display_value(st, form, uid), 200))}")
    kb = Kb([[Btn("✅ Submit", callback_data=f"fm:submit:{len(steps_for(form))}")], [Btn("⬅️ Back", callback_data=f"fm:back:{len(steps_for(form))}"), Btn("❌ Cancel", callback_data="fm:cancel:0")]])
    await show(update, ctx, "\n".join(lines), kb)


async def advance(update, ctx):
    ctx.user_data["form"]["i"] += 1
    await ask(update, ctx)


async def form_text(update, ctx, text: str):
    form = ctx.user_data["form"]
    steps = steps_for(form)
    if form["i"] >= len(steps):
        await update.effective_message.reply_text("👆 উপরের বাটন থেকে <b>Submit</b> বা <b>Cancel</b> চাপুন।", parse_mode=HTML)
        return
    st = steps[form["i"]]
    if st["t"] in ("confirm", "files"):
        await update.effective_message.reply_text("👆 অনুগ্রহ করে বাটন ব্যবহার করুন" + (" অথবা ফাইল পাঠান।" if st["t"] == "files" else "।"))
        return
    ok, val = validate(st, text)
    if not ok:
        await update.effective_message.reply_text(val, parse_mode=HTML)
        return
    form["d"][st["k"]] = val
    await advance(update, ctx)


def compress_image(raw: bytes):
    """ছবি JPEG করে ছোট করে (সাইটের bcsFiles() এর মতো)।"""
    if not Image:
        return raw, "image/jpeg"
    im = Image.open(io.BytesIO(raw))
    im.load()
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    M, q, data = 1400, 80, b""
    for _ in range(3):
        r = min(1, M / max(im.size))
        small = im.resize((max(1, round(im.width * r)), max(1, round(im.height * r))))
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=q)
        data = buf.getvalue()
        if len(data) * 4 / 3 < 900_000:
            break
        M, q = int(M * 0.75), max(50, q - 10)
    return data, "image/jpeg"


async def on_file(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    form = ctx.user_data.get("form")
    msg = update.effective_message
    uid = update.effective_user.id
    if not form:
        await msg.reply_text("📎 ফাইল পাঠানোর আগে মেনু থেকে একটি ফর্ম (Join / Report) শুরু করুন।", reply_markup=main_keyboard())
        return
    steps = steps_for(form)
    st = steps[form["i"]] if form["i"] < len(steps) else None
    if not st or st["t"] != "files":
        await msg.reply_text("⚠️ এই ধাপে ফাইল লাগবে না। বর্তমান প্রশ্নের উত্তর দিন।")
        return
    cur = files_of(uid).setdefault(st["k"], [])
    if len(cur) >= st["max"]:
        await msg.reply_text(f"⚠️ সর্বোচ্চ {st['max']}টি ফাইল দেওয়া যাবে। <b>Done</b> চাপুন।", parse_mode=HTML)
        return
    try:
        if msg.photo:
            tgf, name, mime, size = msg.photo[-1], f"photo_{len(cur) + 1}.jpg", "image/jpeg", msg.photo[-1].file_size or 0
        elif msg.document:
            d = msg.document
            tgf, name, mime, size = d, d.file_name or "file", (d.mime_type or "").lower(), d.file_size or 0
        else:
            return
        allowed = ("image/jpeg", "image/png") + (("application/pdf",) if st.get("pdf") else ())
        if mime not in allowed:
            await msg.reply_text("⚠️ ফাইল টাইপ সঠিক নয়। অনুমোদিত: JPG, PNG" + (", PDF" if st.get("pdf") else "") + "।")
            return
        if size > 5 * 1024 * 1024:
            await msg.reply_text("⚠️ ফাইল ৫ MB এর বেশি। ছোট ফাইল দিন।")
            return
        await msg.chat.send_action(ChatAction.UPLOAD_PHOTO)
        raw = bytes(await (await ctx.bot.get_file(tgf.file_id)).download_as_bytearray())
        if mime == "application/pdf":
            if len(raw) > 3200 * 1024:
                await msg.reply_text("⚠️ PDF সর্বোচ্চ ৩ MB হতে পারবে।")
                return
            out_mime, out = "application/pdf", raw
        else:
            out, out_mime = await asyncio.to_thread(compress_image, raw)
        uri = f"data:{out_mime};base64,{base64.b64encode(out).decode()}"
        if len(uri) > 4_500_000:
            await msg.reply_text("⚠️ ফাইলটি অনেক বড়। ছোট সাইজের ফাইল দিন।")
            return
        cur.append({"name": sstr(name, 200), "type": out_mime, "size": len(raw), "data": uri})
    except Exception as e:
        log.warning("file handling failed: %s", e)
        await msg.reply_text("❌ ফাইলটি পড়া যায়নি। আবার চেষ্টা করুন।")
        return
    if len(cur) >= st["max"]:
        await msg.reply_text(f"✅ ফাইল পাওয়া গেছে ({len(cur)}/{st['max']})।")
        await advance(update, ctx)
    else:
        await msg.reply_text(f"✅ ফাইল পাওয়া গেছে ({len(cur)}/{st['max']})। আরও পাঠান অথবা <b>Done</b> চাপুন।", parse_mode=HTML,
                             reply_markup=Kb([[Btn(f"✅ Done ({len(cur)})", callback_data=f"fm:next:{form['i']}")]]))


# ---- সাবমিট + অ্যাডমিন নোটিফিকেশন ----
def tag(u) -> str:
    return f"\n\n— via Telegram Bot: {tg_user(u)}" if TAG_TELEGRAM else ""


def build_payload(form, u):
    d, ft, uid = form["d"], form["type"], u.id
    fl = files_of(uid)
    if ft == "contact":
        return "contact", {"name": d["name"], "email": d["email"], "phone": d["phone"], "subject": d["subject"], "message": d["message"] + tag(u)}, None
    if ft == "join":
        doc, ph = fl.get("doc", []), fl.get("photo", [])
        nm = lambda l: (f"{l[0]['name']} ({round(l[0]['size'] / 1024)} KB)" if l else "-")
        other = f"Father: {d['father']} | Mother: {d['mother']} | ID document: {nm(doc)} | Photo: {nm(ph)}" + tag(u)
        return "joinRequests", {"name": d["name"], "email": d["email"], "phone": d["phone"], "other_details": other}, (doc + ph)
    if ft == "hire":
        reason = d["reason"]
        if form["meta"].get("hire_tag"):
            reason = form["meta"]["hire_tag"] + "\n\n" + reason
        return "hire", {"subject": d["subject"], "workType": d["workType"], "name": d["name"], "reason": reason + tag(u), "mobile": d["mobile"],
                        "whatsapp": d.get("whatsapp", ""), "email": d["email"], "budget": d["budget"]}, None
    if ft == "report":
        ev = fl.get("evidence", [])
        return "reports", {"caseType": d["caseType"], "description": d["description"], "affectedLink": d.get("affectedLink", ""), "incidentTime": d.get("incidentTime", ""),
                           "name": d["name"], "mobile": d["mobile"], "additional": (d.get("additional", "") + tag(u)).strip(),
                           "evidence": ", ".join(f"{f['name']} ({round(f['size'] / 1024)} KB)" for f in ev)}, ev
    if ft == "service":
        return "serviceRequests", {"service": form["meta"]["name"], "imageLink": d.get("imageLink", ""), "description": d["description"] + tag(u), "phone": d["phone"], "email": d["email"]}, None
    if ft == "contrib":
        return "contributions", {"name": d["name"], "email": d["email"], "title": d["title"], "link": d.get("link", ""), "details": d["details"] + tag(u)}, None
    raise ValueError(ft)


FORM_TITLES = {
    "contact": "📩 Contact Us থেকে নতুন মেসেজ", "joinRequests": "🧑‍💻 Join Team-এ নতুন রিকোয়েস্ট", "contributions": "🤝 নতুন Contribution",
    "hire": "💼 Hire a Member-এ নতুন রিকোয়েস্ট", "reports": "🚨 নতুন Report / Complaint", "serviceRequests": "🛠 নতুন Service Request", "orders": "🛒 নতুন অর্ডার",
}


async def notify_admins(ctx, kind: str, fields: dict, u, key: str):
    if not ADMIN_CHAT_IDS:
        return
    body = "\n".join(f"<b>{esc(k)}:</b> {esc(clip(v, 300))}" for k, v in fields.items() if v not in ("", None))
    text = f"🔔 <b>{FORM_TITLES.get(kind, kind)}</b> <i>(via Telegram Bot)</i>\n👤 {esc(tg_user(u))}\n🆔 <code>{esc(key)}</code>\n\n{body}\n\nAdmin Panel খুলে দেখুন।"
    for cid in ADMIN_CHAT_IDS:
        try:
            await ctx.bot.send_message(cid, safe_cut(text, 4000), parse_mode=HTML)
        except TelegramError as e:
            log.warning("admin notify %s failed: %s", cid, e)


async def form_submit(update, ctx):
    form = ctx.user_data.get("form")
    u = update.effective_user
    if not form:
        return
    ckey = FORM_COOLDOWN_KEY[form["type"]]
    left = cooldown_left(u.id, ckey)
    if left:
        await update.callback_query.answer(f"⏳ {left} সেকেন্ড অপেক্ষা করুন", show_alert=True)
        return
    await show(update, ctx, "⏳ পাঠানো হচ্ছে…")
    try:
        if form["type"] == "order":
            m, d = form["meta"], form["d"]
            paid = m["total"] > 0
            tag_s = f" | TG:@{u.username or u.id}" if TAG_TELEGRAM else ""
            order = {"name": d["name"], "phone": d["payNumber"] if paid else d["whatsapp"], "whatsapp": d["whatsapp"], "address": d["address"], "email": d["email"],
                     "method": d["method"] if paid else "free", "total": m["total"], "itemsText": m["itemsText"] + tag_s, "items": m["items"]}
            key = await submit_order(order)
            kind, notify = "orders", {"name": order["name"], "whatsapp": order["whatsapp"], "email": order["email"], "address": order["address"], "method": order["method"],
                                      "total": order["total"], "items": order["itemsText"]}
            cart = cart_get(ctx)
            for it in m["items"]:
                cart.pop(it["id"], None)
        else:
            kind, payload, files = build_payload(form, u)
            key = await submit_form(kind, payload, files)
            notify = {k: v for k, v in payload.items()}
    except Exception as e:
        log.error("submit failed: %s", e)
        await show(update, ctx, "❌ দুঃখিত, পাঠানো যায়নি। কিছুক্ষণ পর আবার চেষ্টা করুন অথবা <b>Contact Us</b> ব্যবহার করুন।",
                   Kb([[Btn("🔁 Try Again", callback_data=f"fm:submit:{len(steps_for(form))}")], [Btn("❌ Cancel", callback_data="fm:cancel:0")]]))
        return
    LAST_SUBMIT[(u.id, ckey)] = time.time()
    FORM_FILES.pop(u.id, None)
    ctx.user_data["form"] = None
    done_msg = {
        "contact": "✅ <b>ধন্যবাদ!</b> আপনার মেসেজ পাঠানো হয়েছে। আমাদের টিম শীঘ্রই যোগাযোগ করবে।",
        "join": "✅ <b>ধন্যবাদ!</b> আপনার আবেদন জমা হয়েছে। আমাদের টিম যোগাযোগ করবে।",
        "hire": "✅ <b>ধন্যবাদ!</b> আপনার রিকোয়েস্ট জমা হয়েছে। আমাদের টিম যোগাযোগ করবে।",
        "report": "✅ <b>ধন্যবাদ!</b> আপনার রিপোর্ট জমা হয়েছে। আমরা বিষয়টি দেখব।",
        "service": f"✅ <b>ধন্যবাদ!</b> \"{esc(form['meta'].get('name', ''))}\" সার্ভিসের রিকোয়েস্ট জমা হয়েছে।",
        "contrib": "✅ <b>ধন্যবাদ!</b> আপনার সাবমিশন পাওয়া গেছে। টিম রিভিউ করবে।",
        "order": f"✅ <b>Order Confirmed!</b>\n🆔 Order ID: <code>{esc(key)}</code>\n\nআমাদের টিম শীঘ্রই WhatsApp/ফোনে যোগাযোগ করে পেমেন্ট ও ডেলিভারি সম্পন্ন করবে।",
    }[form["type"]]
    await show(update, ctx, done_msg, Kb([[Btn("🏠 Home", callback_data="go:home")]]))
    await notify_admins(ctx, kind, notify, u, key)


# ==========================================================================
#  🧭 অ্যাকশন রাউটার + কলব্যাক + টেক্সট হ্যান্ডলার
# ==========================================================================
ACTIONS = {
    "home": act_home, "about": act_about, "team": act_team, "services": act_services, "courses": act_courses, "store": act_store,
    "work": act_work, "scan": act_scan, "research": act_research, "cart": act_cart, "follow": act_follow, "help": act_help, "contact": act_contact,
}
FORM_ACTIONS = {"join": "join", "hire": "hire", "report": "report"}


def reset_state(ctx):
    ctx.user_data["form"] = None
    ctx.user_data["await"] = None


async def run_action(act: str, update, ctx):
    uid = update.effective_user.id
    reset_state(ctx)
    FORM_FILES.pop(uid, None)
    if act == "courses":
        ctx.user_data["cq"] = ""
    elif act == "store":
        ctx.user_data["sq"] = ""
    if act in FORM_ACTIONS:
        await start_form(update, ctx, FORM_ACTIONS[act])
    elif act in ACTIONS:
        await ACTIONS[act](update, ctx)


async def begin_order(update, ctx, lines):
    """lines = [(item, qty), ...] → চেকআউট ফর্ম শুরু।"""
    total = sum(it["price"] * q for it, q in lines)
    meta = {
        "total": total, "pay": await get_pay(),
        "itemsText": "; ".join(f"{it['name']} ×{q}" for it, q in lines),
        "items": [{"id": it["id"], "name": it["name"], "price": it["price"], "qty": q} for it, q in lines],
    }
    await start_form(update, ctx, "order", meta)


async def on_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""
    answered = False

    async def ans(text=None, alert=False):
        nonlocal answered
        answered = True
        try:
            await q.answer(text, show_alert=alert)
        except TelegramError:
            pass

    try:
        cmd, _, arg = data.partition(":")
        uid = update.effective_user.id
        if cmd == "noop":
            pass
        elif cmd == "go":
            await run_action(arg, update, ctx)
        elif cmd == "ab":
            await act_about(update, ctx, arg)
        elif cmd == "tl":
            await act_team(update, ctx, int(arg))
        elif cmd == "tm":
            await act_team_profile(update, ctx, arg)
        elif cmd == "sl":
            await act_services(update, ctx, int(arg))
        elif cmd == "sv":
            await act_service_detail(update, ctx, arg)
        elif cmd == "sr":
            s = next((x for x in await get_services() if x["id"] == arg), None)
            if s:
                await start_form(update, ctx, "service", {"name": s["name"]})
        elif cmd == "cl":
            f, _, p = arg.partition(":")
            await act_courses(update, ctx, f, int(p or 0))
        elif cmd == "pl":
            c, _, p = arg.partition(":")
            await act_store(update, ctx, c, int(p or 0))
        elif cmd == "cd":
            iid, _, qty = arg.rpartition(":")
            await act_item_detail(update, ctx, iid, int(qty or 1))
        elif cmd == "ad":
            iid, _, qty = arg.rpartition(":")
            if await item_by_id(iid):
                cart = cart_get(ctx)
                cart[iid] = min(10, cart.get(iid, 0) + max(1, int(qty or 1)))
                await ans("Added to cart ✓")
            else:
                await ans("আইটেমটি আর নেই", True)
        elif cmd == "bn":
            iid, _, qty = arg.rpartition(":")
            it = await item_by_id(iid)
            if it:
                await begin_order(update, ctx, [(it, max(1, min(10, int(qty or 1))))])
        elif cmd == "cq":
            iid, _, d = arg.rpartition(":")
            cart = cart_get(ctx)
            if iid in cart:
                cart[iid] = max(1, min(10, cart[iid] + int(d)))
            await act_cart(update, ctx)
        elif cmd == "cx":
            cart_get(ctx).pop(arg, None)
            await act_cart(update, ctx)
        elif cmd == "cc":
            cart_get(ctx).clear()
            await act_cart(update, ctx)
        elif cmd == "co":
            items = {x["id"]: x for x in await all_shop_items()}
            lines = [(items[k], v) for k, v in cart_get(ctx).items() if k in items]
            if lines:
                await begin_order(update, ctx, lines)
            else:
                await ans("Cart is empty", True)
        elif cmd == "rk":
            k, _, p = arg.partition(":")
            await act_resource_kind(update, ctx, k, int(p or 0))
        elif cmd == "pjl":
            await act_projects(update, ctx, int(arg or 0))
        elif cmd == "pj":
            await act_project_detail(update, ctx, arg)
        elif cmd == "ct":
            await start_form(update, ctx, "contrib")
        elif cmd == "f":
            if arg in FORMS:
                await start_form(update, ctx, arg)
        elif cmd == "hf":
            m = next((x for x in await get_team() if x["id"] == arg), None)
            if m:
                tag_s = f"I want to hire: {m['name']}" + (f" ({m['code']})" if m["code"] else "")
                await start_form(update, ctx, "hire", {"hire_tag": tag_s})
        elif cmd == "sc":
            o = scan_opts(ctx)
            if arg in o:
                o[arg] = not o[arg]
            await act_scan(update, ctx)
        elif cmd == "sq":
            ctx.user_data["await"] = "search_c" if arg == "c" else "search_s"
            await ans()
            await ctx.bot.send_message(update.effective_chat.id, "🔎 যা খুঁজতে চান সেই শব্দটি লিখে পাঠান:")
        elif cmd == "sqx":
            ctx.user_data["cq" if arg == "c" else "sq"] = ""
            await (act_courses if arg == "c" else act_store)(update, ctx)
        elif cmd == "fm":
            await form_callback(update, ctx, arg, ans)
        else:
            log.info("unknown callback %s", data)
    except BadRequest as e:
        log.info("BadRequest in callback %s: %s", data, e)
    except Exception:
        log.exception("callback %s failed", data)
        try:
            await ctx.bot.send_message(update.effective_chat.id, "⚠️ কিছু একটা সমস্যা হয়েছে। আবার চেষ্টা করুন।", reply_markup=main_keyboard())
        except TelegramError:
            pass
    finally:
        if not answered:
            await ans()


async def form_callback(update, ctx, arg: str, ans):
    form = ctx.user_data.get("form")
    parts = arg.split(":")
    action = parts[0]
    uid = update.effective_user.id
    if action == "cancel":
        reset_state(ctx)
        FORM_FILES.pop(uid, None)
        await show(update, ctx, "❌ ফর্ম বাতিল করা হয়েছে।", Kb([[Btn("🏠 Home", callback_data="go:home")]]))
        return
    if not form:
        await ans("এই সেশন শেষ হয়ে গেছে। মেনু থেকে আবার শুরু করুন।", True)
        return
    steps = steps_for(form)
    idx = int(parts[1]) if len(parts) > 1 else -1
    if idx != form["i"]:
        await ans("এটি পুরনো বাটন।", True)
        return
    if action == "submit":
        if form["i"] >= len(steps):
            await form_submit(update, ctx)
        return
    if action == "back":
        if form["i"] > 0:
            form["i"] -= 1
            st = steps_for(form)[form["i"]]
            form["d"].pop(st["k"], None)
            files_of(uid).pop(st["k"], None)
        await ask(update, ctx)
        return
    st = steps[form["i"]] if form["i"] < len(steps) else None
    if not st:
        return
    if action == "o" and st["t"] == "choice":
        form["d"][st["k"]] = st["opts"][int(parts[2])]
        await advance(update, ctx)
    elif action == "ok" and st["t"] == "confirm":
        form["d"]["_ok"] = True
        await advance(update, ctx)
    elif action == "skip" and (st.get("opt") or st["t"] == "files"):
        form["d"][st["k"]] = ""
        files_of(uid).pop(st["k"], None)
        await advance(update, ctx)
    elif action == "next" and st["t"] == "files":
        await advance(update, ctx)


URL_LIKE = re.compile(r"^(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:[:/?#]\S*)?$", re.I)


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    text = (msg.text or "").strip()
    if not text:
        return
    act = LABEL2ACT.get(text)
    if act:
        await run_action(act, update, ctx)
        return
    if ctx.user_data.get("form"):
        await form_text(update, ctx, text)
        return
    aw = ctx.user_data.get("await")
    if aw == "scan":
        await do_scan(update, ctx, text)
        return
    if aw in ("search_c", "search_s"):
        ctx.user_data["await"] = None
        if aw == "search_c":
            ctx.user_data["cq"] = text[:80]
            await act_courses(update, ctx, "all", 0)
        else:
            ctx.user_data["sq"] = text[:80]
            await act_store(update, ctx, "all", 0)
        return
    if " " not in text and len(text) <= 500 and URL_LIKE.match(text):
        await do_scan(update, ctx, text)
        return
    await msg.reply_text("🤔 বুঝতে পারিনি। নিচের মেনু থেকে একটি অপশন বেছে নিন 👇", reply_markup=main_keyboard())


async def cmd_start(update, ctx):
    reset_state(ctx)
    await act_start(update, ctx)


async def cmd_menu(update, ctx):
    reset_state(ctx)
    await ctx.bot.send_message(update.effective_chat.id, "📋 <b>মেনু</b> — নিচের অপশন থেকে বেছে নিন 👇", parse_mode=HTML, reply_markup=main_keyboard())


async def cmd_cancel(update, ctx):
    had = bool(ctx.user_data.get("form")) or bool(ctx.user_data.get("await"))
    reset_state(ctx)
    FORM_FILES.pop(update.effective_user.id, None)
    await update.effective_message.reply_text("❌ বাতিল করা হয়েছে।" if had else "কিছু চলছিল না। মেনু থেকে বেছে নিন 👇", reply_markup=main_keyboard())


def make_cmd(act):
    async def _cmd(update, ctx):
        await run_action(act, update, ctx)
    return _cmd


# ---- অ্যাডমিন কমান্ড ----
def is_admin(update) -> bool:
    return update.effective_user is not None and update.effective_user.id in ADMIN_CHAT_IDS


async def cmd_stats(update, ctx):
    if not is_admin(update):
        return
    users = ctx.bot_data.get("users", {})
    await update.effective_message.reply_text(f"📊 মোট বট ইউজার: {len(users)}\n🗄 Cache আইটেম: {len(fb.cache)}")


async def cmd_refresh(update, ctx):
    if not is_admin(update):
        return
    fb.clear()
    await update.effective_message.reply_text("♻️ Cache ক্লিয়ার হয়েছে — পরের রিকোয়েস্টে Firebase থেকে নতুন ডেটা আসবে।")


async def cmd_broadcast(update, ctx):
    if not is_admin(update):
        return
    text = (update.effective_message.text or "").partition(" ")[2].strip()
    if not text:
        await update.effective_message.reply_text("ব্যবহার: /broadcast আপনার মেসেজ (HTML ট্যাগ চলবে)")
        return
    users = list(ctx.bot_data.get("users", {}).keys())
    ok = bad = 0
    await update.effective_message.reply_text(f"📣 {len(users)} জনকে পাঠানো শুরু…")
    for uid in users:
        try:
            await ctx.bot.send_message(uid, text, parse_mode=HTML)
            ok += 1
        except (Forbidden, BadRequest):
            bad += 1
        except TelegramError:
            bad += 1
        await asyncio.sleep(0.05)
    await update.effective_message.reply_text(f"✅ পাঠানো হয়েছে: {ok}\n⚠️ ব্যর্থ/ব্লক: {bad}")


async def track(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if u and not u.is_bot:
        users = ctx.bot_data.setdefault("users", {})
        if u.id not in users:
            users[u.id] = {"name": u.full_name, "username": u.username, "joined": int(time.time())}


async def on_error(update, ctx: ContextTypes.DEFAULT_TYPE):
    log.error("Unhandled error", exc_info=ctx.error)


async def post_init(app: Application):
    await app.bot.set_my_commands([
        BotCommand("start", "বট শুরু / Start"), BotCommand("menu", "মেনু দেখান"), BotCommand("about", "About Us"),
        BotCommand("team", "Our Team"), BotCommand("services", "Services"), BotCommand("courses", "Courses & Shop"),
        BotCommand("store", "Tools Store"), BotCommand("scan", "Thread Scanner"), BotCommand("research", "Research & Projects"),
        BotCommand("join", "Join Our Team"), BotCommand("hire", "Hire a Member"), BotCommand("report", "Report a Case"),
        BotCommand("contact", "Contact Us"), BotCommand("cart", "My Cart"), BotCommand("cancel", "চলমান কাজ বাতিল"), BotCommand("help", "Help"),
    ])
    me = await app.bot.get_me()
    log.info("✅ Bot online: @%s", me.username)


async def post_shutdown(app: Application):
    await fb.close()


def main():
    if not BOT_TOKEN or "YOUR_BOT_TOKEN" in BOT_TOKEN:
        raise SystemExit("❌ BOT_TOKEN সেট করা হয়নি। BOT_TOKEN environment variable-এ আপনার নতুন বট টোকেন দিন।")
    app = (
        Application.builder().token(BOT_TOKEN)
        .persistence(PicklePersistence(filepath=DATA_FILE))
        .concurrent_updates(True)
        .post_init(post_init).post_shutdown(post_shutdown)
        .build()
    )
    app.add_handler(TypeHandler(Update, track), group=-1)
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    for _, act in MENU:
        if act != "home":
            app.add_handler(CommandHandler(act, make_cmd(act)))
    app.add_handler(CommandHandler("home", make_cmd("home")))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("refresh", cmd_refresh))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, on_file))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    log.info("Starting bot…")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
