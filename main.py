import discord
from discord.ext import commands
import logging
from dotenv import load_dotenv
import os
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import random
import asyncio
import json
import re
from datetime import datetime, timedelta
from keep_alive import keep_alive
from pytz import timezone


# ------------- Setup ---------------
load_dotenv()
token = os.getenv('DISCORD_TOKEN')

keep_alive()


VN_TZ = timezone('Asia/Ho_Chi_Minh')
VN_TZ_OFFSET = timedelta(hours=7)

handler = logging.FileHandler(filename='discord.log', encoding='utf-8', mode='w')
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='*', intents=intents)

# ------------- Test ---------------
@bot.event
async def on_member_join(member):
    await member.send(f"Welcome to the server {member.name}")

# ------------- Reminder ---------------

# Format: {user_id: [(reminder_text, trigger_datetime), ...]}
user_reminders = {}

def parse_time_to_seconds(time_str):
    # parse string from "1h30m", "45m", "2h" to seconds
    pattern = re.compile(r'((\d+)h)?((\d+)m)?')
    match = pattern.fullmatch(time_str)
    if not match:
        return None
    hours = int(match.group(2) or 0)
    minutes = int(match.group(4) or 0)
    return hours * 3600 + minutes * 60

async def reminder_check_loop():
    await bot.wait_until_ready()
    while not bot.is_closed():
        now = datetime.utcnow()
        to_remove = []

        for user_id, reminders in user_reminders.items():
            to_keep = []
            for reminder in reminders:
                text = reminder["text"]
                trigger_time = reminder["trigger"]
                repeat = reminder.get("repeat")

                if now >= trigger_time:
                    user = bot.get_user(user_id)
                    if user:
                        try:
                            await user.send(f"⏰ Reminder: {text}")
                        except:
                            pass

                    # Update next repeat time if applicable
                    if repeat == "daily":
                        reminder["trigger"] += timedelta(days=1)
                        to_keep.append(reminder)
                    elif repeat == "weekly":
                        reminder["trigger"] += timedelta(weeks=1)
                        to_keep.append(reminder)
                    elif repeat == "biweekly":
                        reminder["trigger"] += timedelta(weeks=2)
                        to_keep.append(reminder)
                else:
                    to_keep.append(reminder)

            user_reminders[user_id] = to_keep
            if not to_keep:
                to_remove.append(user_id)

        for uid in to_remove:
            user_reminders.pop(uid)
        await asyncio.sleep(30)


# --------------- REMINDER ME ----------------

@bot.command()
async def remindme(ctx, time: str, *, args):
    parts = args.split("|")
    if len(parts) < 1:
        await ctx.send("❗ Syntax: `*remindme <time> <message> | [repeat: daily/weekly/biweekly]`")
        return

    text = parts[0].strip()
    repeat = parts[1].strip().lower() if len(parts) > 1 else None

    if repeat not in [None, "daily", "weekly", "biweekly"]:
        await ctx.send("❗ Only supported repeating values: `daily`, `weekly`, `biweekly`")
        return

    seconds = parse_time_to_seconds(time.lower())
    if seconds is None or seconds <= 0:
        await ctx.send("❗ Invalid time syntax. For example: `15m`, `1h30m`")
        return

    trigger = datetime.utcnow() + timedelta(seconds=seconds)
    user_id = ctx.author.id

    user_reminders.setdefault(user_id, []).append({
        "text": text,
        "trigger": trigger,
        "repeat": repeat
    })
    await ctx.send(f"✅ Reminder has been set at {time}, repeat: `{repeat or 'none'}`.\nContent: {text}")
    
@bot.command()
async def remove_reminder(ctx, index: int):
    user_id = ctx.author.id
    reminders = user_reminders.get(user_id, [])
    if not reminders:
        await ctx.send("📭 You don't have any reminder to remove.")
        return

    if index < 1 or index > len(reminders):
        await ctx.send(f"📛 Please input from 1 to {len(reminders)}")
        return

    removed = reminders.pop(index - 1)
    await ctx.send(f"🗑️ Removed reminder: {removed['text']}")

    if not reminders:
        user_reminders.pop(user_id)
        
@bot.command()
async def my_reminders(ctx):
    user_id = ctx.author.id
    reminders = user_reminders.get(user_id, [])
    if not reminders:
        await ctx.send("📭 You don't have any reminder.")
        return

    embed = discord.Embed(title=f"📆 Reminder of {ctx.author.name}", color=discord.Color.green())
    for i, rem in enumerate(reminders, 1):
        trigger_vn = rem["trigger"] + VN_TZ_OFFSET
        repeat_txt = rem.get("repeat") or "no"
        embed.add_field(
            name=f"{i}. {trigger_vn.strftime('%Y-%m-%d %H:%M:%S')} (GMT+7)",
            value=f"Message: {rem['text']}\nRepeat: {repeat_txt}",
            inline=False
        )
    await ctx.send(embed=embed)

# ------------- Pin notes ---------------

NOTES_FILE = "user_notes.json"

def load_notes():
    try:
        with open(NOTES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}

def save_notes(notes):
    with open(NOTES_FILE, "w", encoding="utf-8") as f:
        json.dump(notes, f, indent=2, ensure_ascii=False)

@bot.command()
async def pin_note(ctx, *, note_text):
    user_id = str(ctx.author.id)
    notes = load_notes()
    user_notes = notes.get(user_id, [])
    user_notes.append({
        "text": note_text,
        "created_at": datetime.utcnow().isoformat()
    })
    notes[user_id] = user_notes
    save_notes(notes)
    await ctx.send("📌 Notes saved!")
    await ctx.message.delete()

@bot.command()
async def my_notes(ctx):
    user_id = str(ctx.author.id)
    notes = load_notes()
    user_notes = notes.get(user_id, [])
    if not user_notes:
        await ctx.author.send("You have no notes yet.")
        await ctx.message.delete()
        return

    embed = discord.Embed(title=f"Notes of {ctx.author.name}", color=discord.Color.blue())
    for i, note in enumerate(user_notes, 1):
        created_str = note.get("created_at", "N/A")
        try:
            created_utc = datetime.fromisoformat(created_str)
            created_vn = created_utc + VN_TZ_OFFSET
            created_fmt = created_vn.strftime("%Y-%m-%d %H:%M:%S")
        except:
            created_fmt = "N/A"

        text = note.get("text", "")
        embed.add_field(name=f"#{i} ({created_fmt} GMT+7)", value=text, inline=False)

    await ctx.author.send(embed=embed)
    await ctx.message.delete()

@bot.command()
async def remove_note(ctx, index: int):
    user_id = str(ctx.author.id)
    notes = load_notes()
    user_notes = notes.get(user_id, [])

    if not user_notes:
        await ctx.send("You have no notes to delete. 🧐")
        await ctx.message.delete()
        return

    if index < 1 or index > len(user_notes):
        await ctx.send(f"Invalid note number. Please select from 1 to {len(user_notes)}. ⁉️")
        await ctx.message.delete()
        return

    removed_note = user_notes.pop(index - 1)
    notes[user_id] = user_notes
    save_notes(notes)
    await ctx.send(f"Removed note #{index}: {removed_note.get('text', '')} ❎")
    await ctx.message.delete()

# ------------- Direct Message ---------------

@bot.command()
async def dm(ctx, *, msg):
    await ctx.author.send(f"`{msg}`")
    await ctx.message.delete()
    
@bot.command()
async def dm_note(ctx, *, msg):
    await ctx.author.send(f"# 📒 Note\n```{msg}```")
    await ctx.message.delete()

# ------------- Reminder ---------------

scheduler = AsyncIOScheduler()
reminder_job = None 
reminder_hour = 10
reminder_minute = 45

reminder_messages = [
    "Đến giờ ăn rồi, đừng để bụng réo nữa! 🧑‍⚕️",
    "Nhắc bạn: thời gian nạp năng lượng đang tới. 🥹",
    "Bụng đói là tín hiệu — mình nhắc bạn ăn ngay. 🍘",
    "Ăn lúc này, khỏe suốt ngày. 🥸",
    "Đừng quên bữa ăn, mình luôn ở đây nhắc bạn. 🫡",
    "Một lời nhắc nhẹ: đã tới giờ ăn rồi. 🫥",
    "Cân bằng năng lượng, bắt đầu từ bữa ăn. ⚡",
    "Đã tới lúc dừng lại và ăn chút đi. 🏃‍♀️💨",
    "Bạn cần nạp? Mình nhắc bạn ăn đúng giờ. ⌚",
    "Tiếp năng lượng nào — giờ ăn đã điểm. 🍛",
    "Đừng bỏ lỡ bữa, mình nhắc bạn kịp thời. 🫠",
    "Ăn đúng giờ, sống trọn năng lượng. ✅",
    "Lắng nghe cái bụng — mình giúp bạn không quên. 😊",
    "Bữa ăn đang chờ — mình nhắc bạn dừng lại một chút. 🤖",
    "Giữ nhịp sống khỏe: ăn đều, ăn đúng giờ. ❤️‍🩹",
    "Đừng có than không biết ăn gì nữa, hãy than đói đi 🫠 🍚",
    "Thực đơn hôm nay: cái gì lạ lạ, ngon ngon, rẻ rẻ và không cần rửa chén! ⁉️",
    "Đói chưa? Ăn gì chưa mn? 🤔",
    "Cơm nước gì chưa người's đẹp? 😋",
    "Có gì ăn không? Đói muốn xỉu rồi nè! 🤏",
    "Đói gòi, đặt cơm ĐÊ!!!!!!!!!!!!!! 🤧",
    "Con người chứ có phải con bot đâu mà không biết đói, lựa món đê 🤖",
    "Vô ăn cơm đi bà con ơi! 😗",
    "Hôm nay mình ăn gì??? 🤨",
    "Có ai nghĩ ra món gì cứu đói chưa? 🙃",
    "Nay có ai đặt cơm chưa, cho tui ké một chân với! 🤣",
]

reminder_water_messages = [
    "ಠ╭╮ಠ 🍵❔❔❔",
    "Nay uống gì thì note lại nhá mọi người",
    "☕🧊❔ ( •̀ ω •́ )✧ ",
    ]

@bot.event
async def on_ready():
    print(f"Welcome back {bot.user.name}")
    global reminder_job

    if not hasattr(bot, 'scheduler_started'):
        setup_reminder_job()
        scheduler.start()
        bot.scheduler_started = True

def setup_reminder_job():
    global reminder_job
    if reminder_job:
        reminder_job.remove()

    reminder_job = scheduler.add_job(
        send_reminder,
        CronTrigger(hour=reminder_hour, minute=reminder_minute, day_of_week='mon-fri', timezone=VN_TZ)
    )
    
    scheduler.add_job(
        send_water_reminder,
        CronTrigger(hour=16, minute=0, day_of_week='mon-fri', timezone=VN_TZ)
    )

@bot.command()
async def reminder(ctx, action: str = None, subaction: str = None, *args):
    global reminder_job, reminder_hour, reminder_minute

    if action == "food":
        if subaction == "stop":
            if reminder_job:
                reminder_job.remove()
                reminder_job = None
                await ctx.send("⛔ Stopped meal reminder. ⛔")
            else:
                await ctx.send("⚠️ No reminders running. ⚠️")

        elif subaction == "start":
            if reminder_job is None:
                setup_reminder_job()
                await ctx.send("✅ Meal reminder turned back on. ✅")
            else:
                await ctx.send("ℹ️ The reminder is running. ℹ️")

        elif subaction == "set":
            if len(args) != 2:
                await ctx.send("❗Correct syntax: `!reminder food set <hour> <minute>`❗")
                return

            try:
                hour = int(args[0])
                minute = int(args[1])
                if not (0 <= hour < 24 and 0 <= minute < 60):
                    raise ValueError

                reminder_hour = hour
                reminder_minute = minute
                setup_reminder_job()
                await ctx.send(f"Reminder time has been reset to **{hour:02d}:{minute:02d}** (Monday - Friday). ✅")

            except ValueError:
                await ctx.send(" Hours and minutes must be valid numbers (0–23 and 0–59). ⁉️")

        else:
            await ctx.send("Use `!reminder food start|stop|set <hour> <minute>`. ❓")



async def send_reminder():
    channel = bot.get_channel(1376457305922732092)  
    if channel:
        message = random.choice(reminder_messages)
        await channel.send(message)
        
async def send_water_reminder():
    channel = bot.get_channel(1376457305922732092)
    if channel:
        message = random.choice(reminder_water_messages)
        embed = discord.Embed(
            description=f"{message} - [Link](https://docs.google.com/spreadsheets/d/1p8h1_3HJ3TJUUBSa1izRLaORXwCyj_BXY3uGrqjzuHo/edit?gid=2067023574)",
            color=discord.Color.teal()
        )
        await channel.send(embed=embed)
# ------------- Message ---------------

@bot.command()
@commands.has_permissions(mention_everyone=True)
async def alert(ctx, *, msg):
    await ctx.message.delete()
    await ctx.send(f"@everyone **{msg}** 🚨")

@bot.command()
async def message(ctx, *, msg):
    await ctx.message.delete()
    await ctx.send(f"{msg}")

# ------------- Random ---------------
@bot.command()
async def pick_random(ctx, *, choices):
    items = [item.strip() for item in choices.split(',') if item.strip()]
    if len(items) < 2:
        await ctx.send("❗ Hãy nhập ít nhất 2 lựa chọn, cách nhau bằng dấu phẩy (,) nhé 🫠.")
        return
    selected = random.choice(items)
    await ctx.send(f"🥢 Hôm nay số trời đã chọn: **||{selected}||** 🥳")

# ------------- Help ---------------

@bot.command(name="helpme")
async def helpme(ctx):
    help_text = """
📖 **Danh sách lệnh bot**:

🔔 **Nhắc nhở tùy chỉnh:**
`*remindme <thời gian> <nội dung>` – Đặt nhắc nhở. \n VD: `!remindme 1h30m uống nước`

🔁 **Reminder lặp lại:**
`*remindme <time> <nội dung> | repeat` – Đặt nhắc nhở có lặp.  
    Ví dụ: `*remindme 1h đi họp | daily`

`*my_reminders` – Xem danh sách reminder
`*remove_reminder <số>` – Xoá reminder theo số

📌 **Ghi chú cá nhân:**
`*pin_note <nội dung>` – Lưu ghi chú cá nhân  
`*my_notes` – Hiển thị các ghi chú của bạn qua DM
`*remove_note <index>` - Chọn note cần xoá

📬 **Gửi tin nhắn riêng:**
`*dm <nội dung>` – Gửi tin nhắn riêng cho chính bạn  
`*dm_note <nội dung>` – Gửi note kiểu đẹp qua DM

🚨 **Thông báo khẩn:**
`*alert <nội dung>` – Gửi @everyone với nội dung kèm cảnh báo

🎲 **Random lựa chọn**
`*pick_random <Option 1, option 2...>` - Bot sẽ chọn giúp bạn kết quả từ danh sách

`🆘 Gõ *helpme để xem lại danh sách này bất kỳ lúc nào.`
"""
    await ctx.send(help_text)

# ------------- Main async runner ---------------

async def main():
    async with bot:
        asyncio.create_task(reminder_check_loop())
        await bot.start(token)

asyncio.run(main())


# ------------- Run Log ---------------

bot.run(token)