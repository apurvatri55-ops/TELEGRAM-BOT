import telebot
from telebot import types
import psycopg2
import psycopg2.extras
from datetime import datetime
import logging
import re
import time
import os

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Bot Configuration - Use environment variables on Railway
BOT_TOKEN = os.environ.get('BOT_TOKEN', "8743612472:AAERI-cJm9zsEunKXIl-bU9cQ2EbRadk8o8")
ADMIN_IDS = [8456077260]  # Replace with your admin IDs
SUPPORT_USERNAME = "@gmail_buyyyer"

# Database configuration for Railway
DATABASE_URL = os.environ.get('DATABASE_URL')

# Task reward amount
TASK_REWARD = 8
MINIMUM_PAYOUT = 15

# Initialize bot
bot = telebot.TeleBot(BOT_TOKEN)

# User sessions for multi-step operations
user_sessions = {}
admin_sessions = {}
payout_sessions = {}

# Database connection function
def get_db_connection():
    if DATABASE_URL:
        try:
            conn = psycopg2.connect(DATABASE_URL)
            return conn
        except Exception as e:
            logger.error(f"Database connection error: {e}")
            return None
    else:
        logger.error("DATABASE_URL not found! Please add PostgreSQL to Railway")
        return None

# Database setup
def init_db():
    conn = get_db_connection()
    if not conn:
        logger.error("Failed to connect to database")
        return
    
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id BIGINT PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            balance REAL DEFAULT 0,
            total_earned REAL DEFAULT 0,
            total_tasks INTEGER DEFAULT 0,
            completed_tasks INTEGER DEFAULT 0,
            pending_tasks INTEGER DEFAULT 0,
            registered_date TEXT,
            last_active TEXT,
            is_banned INTEGER DEFAULT 0,
            is_admin INTEGER DEFAULT 0,
            upi_id TEXT,
            pending_payout REAL DEFAULT 0
        )
    ''')
    
    # Tasks table with unique email constraint
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tasks (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            email TEXT UNIQUE,
            password TEXT,
            task_data TEXT,
            screenshot_path TEXT,
            status TEXT DEFAULT 'pending',
            amount REAL DEFAULT 8,
            submitted_date TEXT,
            reviewed_date TEXT,
            reviewed_by BIGINT,
            admin_notes TEXT,
            completed_date TEXT
        )
    ''')
    
    # Create indexes for better performance
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_email ON tasks(email)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_user_id ON tasks(user_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_status ON tasks(status)')
    
    # Payout requests table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS payouts (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            upi_id TEXT,
            amount REAL,
            status TEXT DEFAULT 'pending',
            requested_date TEXT,
            processed_date TEXT,
            processed_by BIGINT,
            transaction_id TEXT
        )
    ''')
    
    # Admin actions log
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admin_logs (
            id SERIAL PRIMARY KEY,
            admin_id BIGINT,
            admin_name TEXT,
            action TEXT,
            target_user_id BIGINT,
            task_id INTEGER,
            payout_id INTEGER,
            amount REAL,
            details TEXT,
            timestamp TEXT
        )
    ''')
    
    # Bot statistics table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bot_stats (
            id SERIAL PRIMARY KEY,
            stat_name TEXT UNIQUE,
            stat_value INTEGER DEFAULT 0
        )
    ''')
    
    # Insert default stats if not exists
    stats = ['total_accounts', 'confirmed_accounts', 'pending_accounts', 
             'rejected_accounts', 'pending_requests', 'pending_payouts', 'total_payouts']
    for stat in stats:
        cursor.execute('INSERT INTO bot_stats (stat_name, stat_value) VALUES (%s, 0) ON CONFLICT (stat_name) DO NOTHING', (stat,))
    
    conn.commit()
    conn.close()
    logger.info("PostgreSQL database initialized successfully on Railway!")

# Function to check if email is already used
def check_email_duplicate(email):
    conn = get_db_connection()
    if not conn:
        return {'is_duplicate': False}
    
    cursor = conn.cursor()
    cursor.execute('SELECT id, user_id, status, submitted_date FROM tasks WHERE email = %s', (email,))
    result = cursor.fetchone()
    conn.close()
    
    if result:
        task_id, user_id, status, submitted_date = result
        return {
            'is_duplicate': True,
            'task_id': task_id,
            'user_id': user_id,
            'status': status,
            'submitted_date': submitted_date
        }
    
    return {'is_duplicate': False}

# Get user info by ID
def get_user_info(user_id):
    conn = get_db_connection()
    if not conn:
        return None
    
    cursor = conn.cursor()
    cursor.execute('SELECT first_name, username FROM users WHERE user_id = %s', (user_id,))
    result = cursor.fetchone()
    conn.close()
    
    if result:
        return {'first_name': result[0], 'username': result[1]}
    return None

# Helper function to check if user is admin
def is_admin(user_id):
    return user_id in ADMIN_IDS

# Email validation
def validate_email_format(email):
    email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    if re.match(email_pattern, email):
        return True, "✅ Email format accepted"
    return False, "❌ Invalid email format! Please enter a valid email address."

# Get main keyboard
def get_main_keyboard():
    keyboard = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    btn1 = types.KeyboardButton("📝 SUBMIT YOUR ACCOUNT")
    btn2 = types.KeyboardButton("💰 BALANCE")
    btn3 = types.KeyboardButton("📊 MY STATS")
    btn4 = types.KeyboardButton("❓ HELP")
    keyboard.add(btn1, btn2, btn3, btn4)
    return keyboard

# Get admin keyboard
def get_admin_keyboard():
    keyboard = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    btn1 = types.KeyboardButton("📝 SUBMIT YOUR ACCOUNT")
    btn2 = types.KeyboardButton("💰 BALANCE")
    btn3 = types.KeyboardButton("📊 MY STATS")
    btn4 = types.KeyboardButton("❓ HELP")
    btn5 = types.KeyboardButton("👑 ADMIN PANEL")
    keyboard.add(btn1, btn2, btn3, btn4, btn5)
    return keyboard

# Get admin panel inline keyboard
def get_admin_panel_keyboard():
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    btn1 = types.InlineKeyboardButton("👥 User Management", callback_data="admin_users")
    btn2 = types.InlineKeyboardButton("📋 Pending Requests", callback_data="admin_pending")
    btn3 = types.InlineKeyboardButton("📊 Stats", callback_data="admin_stats")
    btn4 = types.InlineKeyboardButton("💸 Pending Payouts", callback_data="admin_payouts")
    btn5 = types.InlineKeyboardButton("📜 Admin Logs", callback_data="admin_logs")
    btn6 = types.InlineKeyboardButton("🔔 Broadcast Message", callback_data="admin_broadcast")
    keyboard.add(btn1, btn2, btn3, btn4, btn5, btn6)
    return keyboard

# User management sub-menu
def get_user_management_keyboard():
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    btn1 = types.InlineKeyboardButton("🔍 Check User Balance", callback_data="admin_check_balance")
    btn2 = types.InlineKeyboardButton("➕ Add Balance", callback_data="admin_add_balance")
    btn3 = types.InlineKeyboardButton("➖ Deduct Balance", callback_data="admin_deduct_balance")
    btn4 = types.InlineKeyboardButton("👤 View User Details", callback_data="admin_view_user")
    btn5 = types.InlineKeyboardButton("📋 All Users", callback_data="admin_all_users")
    btn6 = types.InlineKeyboardButton("📝 Check User Tasks", callback_data="admin_check_tasks")
    btn7 = types.InlineKeyboardButton("🔙 Back to Admin Panel", callback_data="admin_back")
    keyboard.add(btn1, btn2, btn3, btn4, btn5, btn6, btn7)
    return keyboard

# Start command
@bot.message_handler(commands=['start'])
def start_command(message):
    user = message.from_user
    user_id = user.id
    
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database connection error! Please try again later.")
        return
    
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO users (user_id, username, first_name, registered_date, last_active)
        VALUES (%s, %s, %s, %s, %s) ON CONFLICT (user_id) DO NOTHING
    ''', (user_id, user.username or "", user.first_name, datetime.now().isoformat(), datetime.now().isoformat()))
    
    cursor.execute('UPDATE users SET last_active = %s WHERE user_id = %s', 
                   (datetime.now().isoformat(), user_id))
    
    conn.commit()
    conn.close()
    
    if is_admin(user_id):
        reply_markup = get_admin_keyboard()
        admin_notice = "\n\n🔑 You have admin access! Use the ADMIN PANEL button for management."
    else:
        reply_markup = get_main_keyboard()
        admin_notice = ""
    
    welcome_text = f"""
🎉 Welcome {user.first_name} to Gmail Buyer Bot!

Submit Account and earn ₹{TASK_REWARD} per task!

How it works:
• Submit your Gmail/Account details
• Get approved and receive payment
• Request payout (minimum ₹{MINIMUM_PAYOUT})

Available Commands:
📝 SUBMIT YOUR ACCOUNT - Submit new task
💰 BALANCE - Check your earnings & request payout
📊 MY STATS - View your statistics
❓ HELP - Get help and support
{admin_notice}

Support Contact: {SUPPORT_USERNAME}

Start earning now! 🚀
"""
    bot.send_message(message.chat.id, welcome_text, reply_markup=reply_markup)

# Balance command
@bot.message_handler(func=lambda message: message.text == "💰 BALANCE")
def balance_command(message):
    user_id = message.from_user.id
    
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error. Please try again.")
        return
    
    cursor = conn.cursor()
    cursor.execute("SELECT balance, total_earned FROM users WHERE user_id = %s", (user_id,))
    row = cursor.fetchone()
    conn.close()
    
    balance = row[0] if row else 0
    total_earned = row[1] if row else 0
    
    keyboard = types.InlineKeyboardMarkup()
    payout_btn = types.InlineKeyboardButton("💸 Request Payout", callback_data="user_request_payout")
    keyboard.add(payout_btn)
    
    response = f"""
💰 Your Balance

Current Balance: ₹{balance:.2f}
Total Earned: ₹{total_earned:.2f}

Minimum payout: ₹{MINIMUM_PAYOUT}

Click the button below to request payout.

Support: {SUPPORT_USERNAME}
"""
    bot.send_message(message.chat.id, response, reply_markup=keyboard)

# My Stats command
@bot.message_handler(func=lambda message: message.text == "📊 MY STATS")
def my_stats_command(message):
    user_id = message.from_user.id
    
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error. Please try again.")
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT balance, total_earned, registered_date FROM users WHERE user_id = %s', (user_id,))
    row = cursor.fetchone()
    
    cursor.execute('SELECT COUNT(*) FROM tasks WHERE user_id = %s AND status = %s', (user_id, 'approved'))
    confirmed_accounts = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM tasks WHERE user_id = %s AND status = %s', (user_id, 'pending'))
    pending_accounts = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM tasks WHERE user_id = %s AND status = %s', (user_id, 'rejected'))
    rejected_accounts = cursor.fetchone()[0]
    
    conn.close()
    
    if row:
        balance, total_earned, reg_date = row
        response = f"""
📊 Your Statistics

👤 User ID: {user_id}
💰 Balance: ₹{balance:.2f}
💵 Total Earned: ₹{total_earned:.2f}

📧 Account Statistics:
• ✅ Confirmed Accounts: {confirmed_accounts}
• ⏳ Pending Accounts: {pending_accounts}
• ❌ Rejected Accounts: {rejected_accounts}

📅 Member Since: {reg_date[:10]}

Support: {SUPPORT_USERNAME}
"""
        bot.send_message(message.chat.id, response)
    else:
        bot.send_message(message.chat.id, f"❌ User not found!\n\nSupport: {SUPPORT_USERNAME}")

# Help command
@bot.message_handler(func=lambda message: message.text == "❓ HELP")
def help_command(message):
    help_text = f"""
📖 Help & Instructions

How to Submit Task:
1. Click "📝 SUBMIT YOUR ACCOUNT"
2. Enter your Gmail/Account Email
3. Enter your Password
4. Wait for admin approval

Note: 
• Each email can only be submitted ONCE!

Task Status:
• ✅ Approved - ₹{TASK_REWARD} added to balance
• ❌ Rejected - Contact admin for details
• ⏳ Pending - Waiting for verification

Payout:
• Minimum: ₹{MINIMUM_PAYOUT}
• Click "💰 BALANCE" → Request Payout
• Enter UPI ID (e.g., user@fam)
• Enter amount
• Admin will process within 24-48 hours

Support:
Contact {SUPPORT_USERNAME} for any issues or questions.
"""
    bot.send_message(message.chat.id, help_text)

# Admin Panel command
@bot.message_handler(func=lambda message: message.text == "👑 ADMIN PANEL")
def admin_panel_button(message):
    if not is_admin(message.from_user.id):
        bot.send_message(message.chat.id, f"⛔ You are not authorized to use this command.\n\nSupport: {SUPPORT_USERNAME}")
        return
    
    admin_text = f"""
👑 Admin Control Panel

Welcome to the Admin Dashboard!

Select an option from the menu below to manage the bot.

Support: {SUPPORT_USERNAME}
"""
    bot.send_message(message.chat.id, admin_text, reply_markup=get_admin_panel_keyboard())

# Submit task
@bot.message_handler(func=lambda message: message.text == "📝 SUBMIT YOUR ACCOUNT")
def submit_task_start(message):
    user_id = message.from_user.id
    user_sessions[user_id] = {'step': 'awaiting_email'}
    msg = bot.send_message(message.chat.id, 
        f"📝 Task Submission\n\nPlease enter your Gmail/Account Email:\n\n"
        f"Reward: ₹{TASK_REWARD}\n\n"
        f"⚠️ Note: \n"
        f"• Each email can only be submitted once!\n\n"
        f"Type /cancel to cancel\n\nSupport: {SUPPORT_USERNAME}")
    bot.register_next_step_handler(msg, process_email, user_id)

def process_email(message, user_id):
    try:
        if message.text == '/cancel':
            bot.send_message(message.chat.id, "❌ Submission cancelled.", 
                            reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
            if user_id in user_sessions:
                del user_sessions[user_id]
            return
        
        if message.text in ["📝 SUBMIT YOUR ACCOUNT", "💰 BALANCE", "📊 MY STATS", "❓ HELP", "👑 ADMIN PANEL"]:
            bot.send_message(message.chat.id, 
                f"❌ Please enter a valid email address, not a button command.\n\n"
                f"Type /cancel to cancel the submission.\n\nSupport: {SUPPORT_USERNAME}")
            msg = bot.send_message(message.chat.id, "Please enter your email address:")
            bot.register_next_step_handler(msg, process_email, user_id)
            return
        
        if user_id not in user_sessions:
            user_sessions[user_id] = {}
        
        email = message.text.strip().lower()
        
        is_valid, validation_message = validate_email_format(email)
        
        if not is_valid:
            bot.send_message(message.chat.id, 
                f"❌ {validation_message}\n\n"
                f"Please enter a valid email address (e.g., name@gmail.com):\n\n"
                f"Type /cancel to cancel\n\nSupport: {SUPPORT_USERNAME}")
            msg = bot.send_message(message.chat.id, "Please try again with a valid email address:")
            bot.register_next_step_handler(msg, process_email, user_id)
            return
        
        status_msg = bot.send_message(message.chat.id, "🔍 Checking if email is available...")
        
        duplicate_check = check_email_duplicate(email)
        
        if duplicate_check['is_duplicate']:
            original_user = get_user_info(duplicate_check['user_id'])
            original_user_name = original_user['first_name'] if original_user else "Unknown User"
            
            duplicate_message = f"""
❌ EMAIL ALREADY SUBMITTED!

This email address has already been registered in our system.

📋 Submission Details:
• Task ID: {duplicate_check['task_id']}
• Submitted by: {original_user_name}
• Status: {duplicate_check['status'].upper()}
• Date: {duplicate_check['submitted_date'][:19]}

⚠️ Each email can only be submitted ONCE for security reasons.

Support: {SUPPORT_USERNAME}
"""
            bot.edit_message_text(duplicate_message, status_msg.chat.id, status_msg.message_id)
            return
        
        bot.edit_message_text(f"{validation_message}\n\nProceeding to password...", 
                             status_msg.chat.id, status_msg.message_id)
        
        user_sessions[user_id]['email'] = email
        user_sessions[user_id]['step'] = 'awaiting_password'
        
        password_msg = bot.send_message(message.chat.id, 
            f"🔐 Now, please enter your Password:\n\n"
            f"📧 Email: {email}\n\n"
            f"Type /cancel to cancel\n\nSupport: {SUPPORT_USERNAME}")
        
        bot.register_next_step_handler(password_msg, process_password, user_id)
        
    except Exception as e:
        logger.error(f"Error in process_email: {e}")
        bot.send_message(message.chat.id, f"❌ An error occurred. Please try again.\n\nSupport: {SUPPORT_USERNAME}")
        if user_id in user_sessions:
            del user_sessions[user_id]

def process_password(message, user_id):
    try:
        if message.text == '/cancel':
            bot.send_message(message.chat.id, "❌ Submission cancelled.", 
                            reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
            if user_id in user_sessions:
                del user_sessions[user_id]
            return
        
        if message.text in ["📝 SUBMIT YOUR ACCOUNT", "💰 BALANCE", "📊 MY STATS", "❓ HELP", "👑 ADMIN PANEL"]:
            bot.send_message(message.chat.id, 
                f"❌ Please enter your password, not a button command.\n\n"
                f"Type /cancel to cancel the submission.\n\nSupport: {SUPPORT_USERNAME}")
            msg = bot.send_message(message.chat.id, "Please enter your password:")
            bot.register_next_step_handler(msg, process_password, user_id)
            return
        
        if user_id not in user_sessions:
            bot.send_message(message.chat.id, f"❌ Session expired. Please start over.\n\nSupport: {SUPPORT_USERNAME}", 
                            reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
            return
        
        email = user_sessions[user_id].get('email')
        if not email:
            bot.send_message(message.chat.id, f"❌ Session error. Please start over.\n\nSupport: {SUPPORT_USERNAME}")
            if user_id in user_sessions:
                del user_sessions[user_id]
            return
        
        password = message.text.strip()
        
        if not password:
            bot.send_message(message.chat.id, f"❌ Password cannot be empty. Please enter your password:\n\nSupport: {SUPPORT_USERNAME}")
            msg = bot.send_message(message.chat.id, "Please enter your password:")
            bot.register_next_step_handler(msg, process_password, user_id)
            return
        
        username = message.from_user.username or message.from_user.first_name
        
        duplicate_check = check_email_duplicate(email)
        if duplicate_check['is_duplicate']:
            bot.send_message(message.chat.id, 
                f"❌ Submission Failed!\n\n"
                f"This email ({email}) was just submitted by someone else.\n"
                f"Please use a different email address.\n\nSupport: {SUPPORT_USERNAME}",
                reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
            if user_id in user_sessions:
                del user_sessions[user_id]
            return
        
        processing_msg = bot.send_message(message.chat.id, "📝 Submitting your account...")
        
        conn = get_db_connection()
        if not conn:
            bot.send_message(message.chat.id, "❌ Database error. Please try again.")
            return
        
        cursor = conn.cursor()
        
        try:
            cursor.execute('''
                INSERT INTO tasks (user_id, email, password, task_data, submitted_date, amount)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (user_id, email, password, f'Email: {email}\nPassword: {password}', datetime.now().isoformat(), TASK_REWARD))
            task_id = cursor.lastrowid
            
            cursor.execute('UPDATE users SET pending_tasks = pending_tasks + 1, last_active = %s WHERE user_id = %s',
                           (datetime.now().isoformat(), user_id))
            
            cursor.execute('UPDATE bot_stats SET stat_value = stat_value + 1 WHERE stat_name = %s', ('total_accounts',))
            cursor.execute('UPDATE bot_stats SET stat_value = stat_value + 1 WHERE stat_name = %s', ('pending_accounts',))
            cursor.execute('UPDATE bot_stats SET stat_value = stat_value + 1 WHERE stat_name = %s', ('pending_requests',))
            
            conn.commit()
            
            bot.delete_message(processing_msg.chat.id, processing_msg.message_id)
            
            bot.send_message(message.chat.id, 
                f"✅ Task Submitted Successfully!\n\n"
                f"📋 Task ID: {task_id}\n"
                f"📧 Email: {email}\n"
                f"💰 Reward: ₹{TASK_REWARD}\n"
                f"⏳ Status: Pending Approval\n\n"
                f"Your email has been recorded and cannot be used again.\n\n"
                f"You will be notified once admin reviews your task.\n\nSupport: {SUPPORT_USERNAME}",
                reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
            
            # Notify admins
            for admin_id in ADMIN_IDS:
                try:
                    admin_text = f"""
🔔 New Account Submission

📋 Task ID: {task_id}
👤 User: {username}
🆔 User ID: {user_id}
📧 Email: {email}
🔐 Password: {password}
💰 Reward: ₹{TASK_REWARD}
⏰ Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

Use Admin Panel → Pending Requests to review.
"""
                    bot.send_message(admin_id, admin_text)
                except Exception as e:
                    logger.error(f"Failed to notify admin: {e}")
                    
        except psycopg2.IntegrityError as e:
            bot.delete_message(processing_msg.chat.id, processing_msg.message_id)
            if "unique constraint" in str(e).lower():
                bot.send_message(message.chat.id, 
                    f"❌ Submission Failed!\n\n"
                    f"This email ({email}) has already been submitted.\n"
                    f"Each email can only be used once.\n\n"
                    f"Please use a different email address.\n\nSupport: {SUPPORT_USERNAME}",
                    reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
            else:
                bot.send_message(message.chat.id, 
                    f"❌ An error occurred. Please try again later.\n\nSupport: {SUPPORT_USERNAME}")
            logger.error(f"Database error: {e}")
        except Exception as e:
            bot.delete_message(processing_msg.chat.id, processing_msg.message_id)
            bot.send_message(message.chat.id, f"❌ An error occurred. Please try again.\n\nSupport: {SUPPORT_USERNAME}")
            logger.error(f"Unexpected error: {e}")
        finally:
            conn.close()
        
        if user_id in user_sessions:
            del user_sessions[user_id]
            
    except Exception as e:
        logger.error(f"Error in process_password: {e}")
        bot.send_message(message.chat.id, f"❌ An error occurred. Please try again.\n\nSupport: {SUPPORT_USERNAME}")
        if user_id in user_sessions:
            del user_sessions[user_id]

# Cancel command
@bot.message_handler(commands=['cancel'])
def cancel_command(message):
    user_id = message.from_user.id
    if user_id in user_sessions:
        del user_sessions[user_id]
    if user_id in payout_sessions:
        del payout_sessions[user_id]
    bot.send_message(message.chat.id, "❌ Operation cancelled.", 
                    reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())

# User payout request callback
@bot.callback_query_handler(func=lambda call: call.data == "user_request_payout")
def user_request_payout_callback(call):
    user_id = call.from_user.id
    
    conn = get_db_connection()
    if not conn:
        bot.answer_callback_query(call.id, "❌ Database error!", show_alert=True)
        return
    
    cursor = conn.cursor()
    cursor.execute("SELECT balance FROM users WHERE user_id = %s", (user_id,))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        bot.answer_callback_query(call.id, "❌ User not found!", show_alert=True)
        return
    
    balance = result[0]
    
    if balance < MINIMUM_PAYOUT:
        bot.answer_callback_query(call.id, f"❌ Minimum payout is ₹{MINIMUM_PAYOUT}! You have ₹{balance:.2f}", show_alert=True)
        return
    
    payout_sessions[user_id] = {'step': 'awaiting_upi'}
    msg = bot.send_message(call.message.chat.id, 
        f"💸 Payout Request\n\n"
        f"Your balance: ₹{balance:.2f}\n"
        f"Minimum payout: ₹{MINIMUM_PAYOUT}\n\n"
        f"Please enter your UPI ID:\n\n"
        f"Examples:\n"
        f"• user@fam\n"
        f"• username@okhdfcbank\n"
        f"• contact@ybl\n\n"
        f"Type /cancel to cancel\n\nSupport: {SUPPORT_USERNAME}")
    bot.register_next_step_handler(msg, process_upi_id, user_id)
    
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except:
        pass
    
    bot.answer_callback_query(call.id)

def process_upi_id(message, user_id):
    if message.text == '/cancel':
        bot.send_message(message.chat.id, "❌ Payout cancelled.", 
                        reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
        if user_id in payout_sessions:
            del payout_sessions[user_id]
        return
    
    upi_id = message.text.strip().lower()
    
    if '@' not in upi_id:
        msg = bot.send_message(message.chat.id, 
            f"❌ Invalid UPI ID!\n\n"
            f"UPI ID must contain '@' symbol.\n\n"
            f"Examples:\n"
            f"• user@fam\n"
            f"• username@okhdfcbank\n\n"
            f"Please enter a valid UPI ID:\n\nSupport: {SUPPORT_USERNAME}")
        bot.register_next_step_handler(msg, process_upi_id, user_id)
        return
    
    parts = upi_id.split('@')
    
    if len(parts) != 2 or len(parts[0]) < 3 or len(parts[1]) < 2:
        msg = bot.send_message(message.chat.id, 
            f"❌ Invalid UPI ID format!\n\n"
            f"UPI ID should be like: username@bankname\n\n"
            f"Please enter a valid UPI ID:\n\nSupport: {SUPPORT_USERNAME}")
        bot.register_next_step_handler(msg, process_upi_id, user_id)
        return
    
    payout_sessions[user_id] = {'upi_id': upi_id, 'step': 'awaiting_amount'}
    
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error. Please try again.")
        return
    
    cursor = conn.cursor()
    cursor.execute("SELECT balance FROM users WHERE user_id = %s", (user_id,))
    balance = cursor.fetchone()[0]
    conn.close()
    
    msg = bot.send_message(message.chat.id, 
        f"✅ UPI ID Accepted: {upi_id}\n\n"
        f"💰 Enter withdrawal amount:\n\n"
        f"Available balance: ₹{balance:.2f}\n"
        f"Minimum: ₹{MINIMUM_PAYOUT}\n\n"
        f"Enter amount (e.g., 50):\n\nSupport: {SUPPORT_USERNAME}")
    bot.register_next_step_handler(msg, process_payout_amount, user_id)

def process_payout_amount(message, user_id):
    try:
        amount = float(message.text.strip())
        
        conn = get_db_connection()
        if not conn:
            bot.send_message(message.chat.id, "❌ Database error. Please try again.")
            return
        
        cursor = conn.cursor()
        cursor.execute("SELECT balance FROM users WHERE user_id = %s", (user_id,))
        balance = cursor.fetchone()[0]
        conn.close()
        
        if amount < MINIMUM_PAYOUT:
            bot.send_message(message.chat.id, 
                f"❌ Minimum payout amount is ₹{MINIMUM_PAYOUT}!\n\nYour balance: ₹{balance:.2f}\n\nSupport: {SUPPORT_USERNAME}")
            return
        
        if amount > balance:
            bot.send_message(message.chat.id, 
                f"❌ Insufficient balance!\n\nYour balance: ₹{balance:.2f}\nRequested: ₹{amount:.2f}\n\nSupport: {SUPPORT_USERNAME}")
            return
        
        if amount <= 0:
            raise ValueError
            
    except:
        bot.send_message(message.chat.id, f"❌ Invalid amount! Please enter a valid number.\n\nSupport: {SUPPORT_USERNAME}")
        return
    
    upi_id = payout_sessions[user_id]['upi_id']
    
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error. Please try again.")
        return
    
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO payouts (user_id, upi_id, amount, requested_date, status)
        VALUES (%s, %s, %s, %s, %s)
    ''', (user_id, upi_id, amount, datetime.now().isoformat(), 'pending'))
    payout_id = cursor.lastrowid
    
    cursor.execute('UPDATE users SET pending_payout = %s WHERE user_id = %s', (amount, user_id))
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value + 1 WHERE stat_name = %s', ('pending_payouts',))
    
    conn.commit()
    conn.close()
    
    del payout_sessions[user_id]
    
    bot.send_message(message.chat.id, 
        f"✅ Payout Request Submitted!\n\n"
        f"📋 Request ID: {payout_id}\n"
        f"💰 Amount: ₹{amount:.2f}\n"
        f"💳 UPI ID: {upi_id}\n"
        f"⏳ Status: Pending\n\n"
        f"Admin will process your request soon.\n\nSupport: {SUPPORT_USERNAME}",
        reply_markup=get_main_keyboard() if not is_admin(user_id) else get_admin_keyboard())
    
    for admin_id in ADMIN_IDS:
        try:
            admin_text = f"""
🔔 New Payout Request

📋 Request ID: {payout_id}
👤 User ID: {user_id}
👤 Name: {message.from_user.first_name}
💰 Amount: ₹{amount:.2f}
💳 UPI ID: {upi_id}
⏰ Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

Use Admin Panel → Pending Payouts to process.
"""
            bot.send_message(admin_id, admin_text)
        except Exception as e:
            logger.error(f"Failed to notify admin: {e}")

# Admin callback handler
@bot.callback_query_handler(func=lambda call: call.data.startswith("admin_") or call.data.startswith("approve_") or call.data.startswith("reject_"))
def admin_callback_handler(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔ Unauthorized!", show_alert=True)
        return
    
    # Admin Panel Main Menu
    if call.data == "admin_users":
        bot.edit_message_text("👥 User Management\n\nSelect an option:", 
                             call.message.chat.id, call.message.message_id,
                             reply_markup=get_user_management_keyboard())
    
    elif call.data == "admin_pending":
        show_pending_tasks(call)
    
    elif call.data == "admin_stats":
        show_admin_stats(call)
    
    elif call.data == "admin_payouts":
        show_pending_payouts(call)
    
    elif call.data == "admin_logs":
        show_admin_logs(call)
    
    elif call.data == "admin_broadcast":
        ask_for_broadcast(call)
    
    elif call.data == "admin_back":
        bot.edit_message_text("👑 Admin Control Panel\n\nWelcome back!", 
                             call.message.chat.id, call.message.message_id,
                             reply_markup=get_admin_panel_keyboard())
    
    # User Management Sub-menu
    elif call.data == "admin_check_balance":
        ask_for_user_id(call, "check_balance")
    
    elif call.data == "admin_add_balance":
        ask_for_user_id(call, "add_balance")
    
    elif call.data == "admin_deduct_balance":
        ask_for_user_id(call, "deduct_balance")
    
    elif call.data == "admin_view_user":
        ask_for_user_id(call, "view_user")
    
    elif call.data == "admin_all_users":
        show_all_users(call)
    
    elif call.data == "admin_check_tasks":
        ask_for_user_id(call, "check_tasks")
    
    # Task Approval/Rejection
    elif call.data.startswith("approve_task_"):
        process_task_approval(call)
    
    elif call.data.startswith("reject_task_"):
        process_task_rejection(call)
    
    # Payout Approval/Rejection
    elif call.data.startswith("approve_payout_"):
        process_payout_approval(call)
    
    elif call.data.startswith("reject_payout_"):
        process_payout_rejection(call)
    
    bot.answer_callback_query(call.id)

# User management functions
def ask_for_user_id(call, action):
    admin_sessions[call.from_user.id] = {'action': action}
    msg = bot.send_message(call.message.chat.id, 
        f"📝 Please enter the User ID:\n\nExample: 8774393225\n\n(Type /cancel to cancel)")
    bot.register_next_step_handler(msg, process_user_id, call.from_user.id, action)
    bot.delete_message(call.message.chat.id, call.message.message_id)

def process_user_id(message, admin_id, action):
    if message.text == '/cancel':
        bot.send_message(message.chat.id, "❌ Operation cancelled.", 
                        reply_markup=get_admin_keyboard())
        if admin_id in admin_sessions:
            del admin_sessions[admin_id]
        return
    
    try:
        user_id = int(message.text.strip())
    except:
        bot.send_message(message.chat.id, "❌ Invalid User ID! Please enter a number.")
        return
    
    if action == "check_balance":
        check_user_balance(message, user_id)
    elif action == "add_balance":
        ask_for_amount(message, user_id, "add")
    elif action == "deduct_balance":
        ask_for_amount(message, user_id, "deduct")
    elif action == "view_user":
        view_user_details(message, user_id)
    elif action == "check_tasks":
        check_user_tasks(message, user_id)

def check_user_balance(message, user_id):
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error!")
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT balance, first_name, username FROM users WHERE user_id = %s', (user_id,))
    row = cursor.fetchone()
    conn.close()
    
    if row:
        balance, name, username = row
        response = f"""
🔍 User Balance

👤 User: {name}
🆔 ID: {user_id}
📝 Username: @{username if username else 'N/A'}
💰 Balance: ₹{balance:.2f}

Support: {SUPPORT_USERNAME}
"""
        bot.send_message(message.chat.id, response)
    else:
        bot.send_message(message.chat.id, f"❌ User with ID {user_id} not found!\n\nSupport: {SUPPORT_USERNAME}")

def ask_for_amount(message, user_id, operation):
    admin_sessions[message.from_user.id] = {'action': operation, 'target_user': user_id}
    msg = bot.send_message(message.chat.id, 
        f"💰 Enter amount to {operation} for user {user_id}:\n\nExample: 50")
    bot.register_next_step_handler(msg, process_amount, message.from_user.id, user_id, operation)

def process_amount(message, admin_id, user_id, operation):
    try:
        amount = float(message.text.strip())
        if amount <= 0:
            raise ValueError
    except:
        bot.send_message(message.chat.id, "❌ Invalid amount! Please enter a positive number.")
        return
    
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error!")
        return
    
    cursor = conn.cursor()
    
    if operation == "add":
        cursor.execute('UPDATE users SET balance = balance + %s, total_earned = total_earned + %s WHERE user_id = %s',
                      (amount, amount, user_id))
        action_text = f"added ₹{amount}"
        user_message = f"✅ Balance Updated!\n\n💰 ₹{amount} has been added to your balance.\n\nSupport: {SUPPORT_USERNAME}"
    else:
        cursor.execute('SELECT balance FROM users WHERE user_id = %s', (user_id,))
        current_balance = cursor.fetchone()[0]
        if current_balance < amount:
            bot.send_message(message.chat.id, f"❌ Insufficient balance! User only has ₹{current_balance:.2f}")
            conn.close()
            return
        cursor.execute('UPDATE users SET balance = balance - %s WHERE user_id = %s', (amount, user_id))
        action_text = f"deducted ₹{amount}"
        user_message = f"⚠️ Balance Updated!\n\n💰 ₹{amount} has been deducted from your balance.\n\nSupport: {SUPPORT_USERNAME}"
    
    cursor.execute('''
        INSERT INTO admin_logs (admin_id, admin_name, action, target_user_id, amount, details, timestamp)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    ''', (admin_id, message.from_user.first_name, f"{operation}_balance", user_id, amount, 
          f"{action_text} by admin", datetime.now().isoformat()))
    
    conn.commit()
    conn.close()
    
    try:
        bot.send_message(user_id, user_message)
    except:
        pass
    
    bot.send_message(message.chat.id, f"✅ Successfully {action_text} to user {user_id}!")
    
    if admin_id in admin_sessions:
        del admin_sessions[admin_id]

def view_user_details(message, user_id):
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error!")
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT first_name, username, balance, registered_date, total_earned FROM users WHERE user_id = %s', (user_id,))
    row = cursor.fetchone()
    
    cursor.execute('SELECT COUNT(*) FROM tasks WHERE user_id = %s AND status = %s', (user_id, 'approved'))
    confirmed = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM tasks WHERE user_id = %s AND status = %s', (user_id, 'pending'))
    pending = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM tasks WHERE user_id = %s AND status = %s', (user_id, 'rejected'))
    rejected = cursor.fetchone()[0]
    
    conn.close()
    
    if row:
        name, username, balance, reg_date, total_earned = row
        response = f"""
👤 User Details

📛 Name: {name}
🆔 User ID: {user_id}
📝 Username: @{username if username else 'N/A'}

💰 Balance: ₹{balance:.2f}
💵 Total Earned: ₹{total_earned:.2f}

📧 Account Statistics:
• ✅ Confirmed: {confirmed}
• ⏳ Pending: {pending}
• ❌ Rejected: {rejected}

📅 Registered: {reg_date[:10]}

Support: {SUPPORT_USERNAME}
"""
        bot.send_message(message.chat.id, response)
    else:
        bot.send_message(message.chat.id, f"❌ User with ID {user_id} not found!\n\nSupport: {SUPPORT_USERNAME}")

def check_user_tasks(message, user_id):
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error!")
        return
    
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, email, password, status, submitted_date, reviewed_date, amount
        FROM tasks 
        WHERE user_id = %s
        ORDER BY submitted_date DESC
    ''', (user_id,))
    
    tasks = cursor.fetchall()
    
    cursor.execute('SELECT first_name, username FROM users WHERE user_id = %s', (user_id,))
    user_info = cursor.fetchone()
    conn.close()
    
    if not tasks:
        bot.send_message(message.chat.id, f"📝 User has not submitted any tasks yet.\n\nSupport: {SUPPORT_USERNAME}")
        return
    
    total_tasks = len(tasks)
    approved_tasks = sum(1 for t in tasks if t[3] == 'approved')
    rejected_tasks = sum(1 for t in tasks if t[3] == 'rejected')
    pending_tasks = sum(1 for t in tasks if t[3] == 'pending')
    
    user_name = user_info[0] if user_info else "Unknown"
    username = user_info[1] if user_info else "N/A"
    
    summary = f"""
📋 TASK REPORT FOR USER

👤 Name: {user_name}
🆔 User ID: {user_id}
📝 Username: @{username if username else 'N/A'}

📊 Statistics:
• Total Accounts: {total_tasks}
• ✅ Confirmed: {approved_tasks}
• ❌ Rejected: {rejected_tasks}
• ⏳ Pending: {pending_tasks}

Account Details:
━━━━━━━━━━━━━━━━
"""
    
    bot.send_message(message.chat.id, summary)
    
    for task in tasks:
        task_id, email, password, status, submitted_date, reviewed_date, amount = task
        
        if status == 'approved':
            status_emoji = "✅"
        elif status == 'rejected':
            status_emoji = "❌"
        else:
            status_emoji = "⏳"
        
        task_text = f"""
{status_emoji} Account #{task_id}
📧 Email: {email}
🔐 Password: {password}
💰 Reward: ₹{amount}
📅 Submitted: {submitted_date[:19] if submitted_date else 'N/A'}
Status: {status.upper()}
"""
        
        bot.send_message(message.chat.id, task_text)
        time.sleep(0.3)

def show_all_users(call):
    conn = get_db_connection()
    if not conn:
        bot.edit_message_text("❌ Database error!", call.message.chat.id, call.message.message_id)
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT user_id, first_name, username, balance FROM users ORDER BY registered_date DESC')
    users = cursor.fetchall()
    conn.close()
    
    if not users:
        bot.edit_message_text("No users found.", call.message.chat.id, call.message.message_id)
        return
    
    response = "📋 All Users List\n\n"
    for user in users[:20]:
        user_id, name, username, balance = user
        response += f"• ID: {user_id}\n  Name: {name}\n  Balance: ₹{balance:.2f}\n\n"
    
    if len(users) > 20:
        response += f"\nShowing first 20 of {len(users)} users"
    
    response += f"\n\nSupport: {SUPPORT_USERNAME}"
    
    bot.edit_message_text(response, call.message.chat.id, call.message.message_id)

def show_pending_tasks(call):
    conn = get_db_connection()
    if not conn:
        bot.edit_message_text("❌ Database error!", call.message.chat.id, call.message.message_id)
        return
    
    cursor = conn.cursor()
    cursor.execute('''
        SELECT t.id, t.user_id, t.email, t.password, t.task_data, t.submitted_date, u.first_name, u.username
        FROM tasks t
        JOIN users u ON t.user_id = u.user_id
        WHERE t.status = 'pending'
        ORDER BY t.submitted_date ASC
    ''')
    tasks = cursor.fetchall()
    conn.close()
    
    if not tasks:
        bot.edit_message_text("✅ No pending requests!", 
                             call.message.chat.id, call.message.message_id)
        return
    
    bot.delete_message(call.message.chat.id, call.message.message_id)
    
    for task in tasks:
        task_id, user_id, email, password, task_data, submitted_date, user_name, username = task
        
        keyboard = types.InlineKeyboardMarkup(row_width=2)
        approve_btn = types.InlineKeyboardButton("✅ Approve", callback_data=f"approve_task_{task_id}")
        reject_btn = types.InlineKeyboardButton("❌ Reject", callback_data=f"reject_task_{task_id}")
        keyboard.add(approve_btn, reject_btn)
        
        text = f"""
📋 Pending Account #{task_id}

👤 User: {user_name}
🆔 ID: {user_id}
📧 Email: {email}
🔐 Password: {password}
💰 Reward: ₹{TASK_REWARD}
⏰ Submitted: {submitted_date[:19]}
"""
        bot.send_message(call.message.chat.id, text, reply_markup=keyboard)

def process_task_approval(call):
    task_id = int(call.data.split("_")[2])
    
    conn = get_db_connection()
    if not conn:
        bot.answer_callback_query(call.id, "❌ Database error!", show_alert=True)
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT status, user_id FROM tasks WHERE id = %s', (task_id,))
    result = cursor.fetchone()
    
    if not result:
        bot.answer_callback_query(call.id, "❌ Task not found!", show_alert=True)
        conn.close()
        return
    
    current_status, user_id = result
    
    if current_status != 'pending':
        bot.answer_callback_query(call.id, f"❌ Task already {current_status}!", show_alert=True)
        conn.close()
        return
    
    cursor.execute('''
        UPDATE tasks 
        SET status = 'approved', reviewed_date = %s, reviewed_by = %s, completed_date = %s
        WHERE id = %s
    ''', (datetime.now().isoformat(), call.from_user.id, datetime.now().isoformat(), task_id))
    
    cursor.execute('''
        UPDATE users 
        SET balance = balance + %s, 
            total_earned = total_earned + %s,
            completed_tasks = completed_tasks + 1,
            pending_tasks = pending_tasks - 1,
            last_active = %s
        WHERE user_id = %s
    ''', (TASK_REWARD, TASK_REWARD, datetime.now().isoformat(), user_id))
    
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value + 1 WHERE stat_name = %s', ('confirmed_accounts',))
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value - 1 WHERE stat_name = %s', ('pending_accounts',))
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value - 1 WHERE stat_name = %s', ('pending_requests',))
    
    cursor.execute('''
        INSERT INTO admin_logs (admin_id, admin_name, action, target_user_id, task_id, amount, details, timestamp)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ''', (call.from_user.id, call.from_user.first_name, "approve_task", user_id, task_id, TASK_REWARD,
          f"Approved task #{task_id}", datetime.now().isoformat()))
    
    conn.commit()
    conn.close()
    
    try:
        bot.send_message(user_id,
            f"✅ Account Approved!\n\n"
            f"Your account (#{task_id}) has been approved!\n"
            f"💰 ₹{TASK_REWARD} has been added to your balance.\n\n"
            f"Support: {SUPPORT_USERNAME}")
    except:
        pass
    
    bot.answer_callback_query(call.id, f"✅ Account #{task_id} approved! ₹{TASK_REWARD} added.", show_alert=True)
    bot.delete_message(call.message.chat.id, call.message.message_id)

def process_task_rejection(call):
    task_id = int(call.data.split("_")[2])
    
    conn = get_db_connection()
    if not conn:
        bot.answer_callback_query(call.id, "❌ Database error!", show_alert=True)
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT status, user_id FROM tasks WHERE id = %s', (task_id,))
    result = cursor.fetchone()
    
    if not result:
        bot.answer_callback_query(call.id, "❌ Task not found!", show_alert=True)
        conn.close()
        return
    
    current_status, user_id = result
    
    if current_status != 'pending':
        bot.answer_callback_query(call.id, f"❌ Task already {current_status}!", show_alert=True)
        conn.close()
        return
    
    cursor.execute('''
        UPDATE tasks 
        SET status = 'rejected', reviewed_date = %s, reviewed_by = %s
        WHERE id = %s
    ''', (datetime.now().isoformat(), call.from_user.id, task_id))
    
    cursor.execute('UPDATE users SET pending_tasks = pending_tasks - 1 WHERE user_id = %s', (user_id,))
    
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value + 1 WHERE stat_name = %s', ('rejected_accounts',))
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value - 1 WHERE stat_name = %s', ('pending_accounts',))
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value - 1 WHERE stat_name = %s', ('pending_requests',))
    
    cursor.execute('''
        INSERT INTO admin_logs (admin_id, admin_name, action, target_user_id, task_id, details, timestamp)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    ''', (call.from_user.id, call.from_user.first_name, "reject_task", user_id, task_id,
          f"Rejected task #{task_id}", datetime.now().isoformat()))
    
    conn.commit()
    conn.close()
    
    try:
        bot.send_message(user_id,
            f"❌ Account Rejected\n\n"
            f"Your account (#{task_id}) has been rejected.\n"
            f"Please contact {SUPPORT_USERNAME} for more information.")
    except:
        pass
    
    bot.answer_callback_query(call.id, f"✅ Account #{task_id} has been rejected.", show_alert=True)
    bot.delete_message(call.message.chat.id, call.message.message_id)

def show_pending_payouts(call):
    conn = get_db_connection()
    if not conn:
        bot.edit_message_text("❌ Database error!", call.message.chat.id, call.message.message_id)
        return
    
    cursor = conn.cursor()
    cursor.execute('''
        SELECT p.id, p.user_id, p.upi_id, p.amount, p.requested_date, u.first_name, u.username
        FROM payouts p
        JOIN users u ON p.user_id = u.user_id
        WHERE p.status = 'pending'
        ORDER BY p.requested_date ASC
    ''')
    payouts = cursor.fetchall()
    conn.close()
    
    if not payouts:
        bot.edit_message_text("✅ No pending payouts!", 
                             call.message.chat.id, call.message.message_id)
        return
    
    bot.delete_message(call.message.chat.id, call.message.message_id)
    
    for payout in payouts:
        payout_id, user_id, upi_id, amount, requested_date, user_name, username = payout
        
        keyboard = types.InlineKeyboardMarkup(row_width=2)
        approve_btn = types.InlineKeyboardButton("✅ Approve Payout", callback_data=f"approve_payout_{payout_id}")
        reject_btn = types.InlineKeyboardButton("❌ Reject Payout", callback_data=f"reject_payout_{payout_id}")
        keyboard.add(approve_btn, reject_btn)
        
        text = f"""
💸 Pending Payout #{payout_id}

👤 User: {user_name}
🆔 ID: {user_id}
📝 Username: @{username if username else 'N/A'}
💰 Amount: ₹{amount:.2f}
💳 UPI ID: {upi_id}
⏰ Requested: {requested_date[:19]}

⚠️ Instructions:
1. Send the amount to the UPI ID above
2. Click "Approve Payout" after sending
3. Amount will be deducted from user's balance

Support: {SUPPORT_USERNAME}
"""
        bot.send_message(call.message.chat.id, text, reply_markup=keyboard)

def process_payout_approval(call):
    payout_id = int(call.data.split("_")[2])
    
    conn = get_db_connection()
    if not conn:
        bot.answer_callback_query(call.id, "❌ Database error!", show_alert=True)
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT user_id, amount, status FROM payouts WHERE id = %s', (payout_id,))
    result = cursor.fetchone()
    
    if not result:
        bot.answer_callback_query(call.id, "❌ Payout not found!", show_alert=True)
        conn.close()
        return
    
    user_id, amount, status = result
    
    if status != 'pending':
        bot.answer_callback_query(call.id, f"❌ Payout already {status}!", show_alert=True)
        conn.close()
        return
    
    cursor.execute('''
        UPDATE payouts 
        SET status = 'completed', processed_date = %s, processed_by = %s
        WHERE id = %s
    ''', (datetime.now().isoformat(), call.from_user.id, payout_id))
    
    cursor.execute('UPDATE users SET balance = balance - %s WHERE user_id = %s', (amount, user_id))
    
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value - 1 WHERE stat_name = %s', ('pending_payouts',))
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value + 1 WHERE stat_name = %s', ('total_payouts',))
    
    cursor.execute('''
        INSERT INTO admin_logs (admin_id, admin_name, action, target_user_id, payout_id, amount, details, timestamp)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ''', (call.from_user.id, call.from_user.first_name, "approve_payout", user_id, payout_id, amount,
          f"Approved payout #{payout_id} of ₹{amount}", datetime.now().isoformat()))
    
    conn.commit()
    conn.close()
    
    try:
        bot.send_message(user_id,
            f"✅ Payout Approved!\n\n"
            f"Your payout request (#{payout_id}) has been approved!\n"
            f"💰 Amount: ₹{amount:.2f}\n\n"
            f"The amount has been sent to your UPI ID.\n"
            f"Support: {SUPPORT_USERNAME}")
    except:
        pass
    
    bot.answer_callback_query(call.id, f"✅ Payout #{payout_id} approved!", show_alert=True)
    bot.delete_message(call.message.chat.id, call.message.message_id)

def process_payout_rejection(call):
    payout_id = int(call.data.split("_")[2])
    
    conn = get_db_connection()
    if not conn:
        bot.answer_callback_query(call.id, "❌ Database error!", show_alert=True)
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT user_id, amount, status FROM payouts WHERE id = %s', (payout_id,))
    result = cursor.fetchone()
    
    if not result:
        bot.answer_callback_query(call.id, "❌ Payout not found!", show_alert=True)
        conn.close()
        return
    
    user_id, amount, status = result
    
    if status != 'pending':
        bot.answer_callback_query(call.id, f"❌ Payout already {status}!", show_alert=True)
        conn.close()
        return
    
    cursor.execute('''
        UPDATE payouts 
        SET status = 'rejected', processed_date = %s, processed_by = %s
        WHERE id = %s
    ''', (datetime.now().isoformat(), call.from_user.id, payout_id))
    
    cursor.execute('UPDATE bot_stats SET stat_value = stat_value - 1 WHERE stat_name = %s', ('pending_payouts',))
    
    cursor.execute('''
        INSERT INTO admin_logs (admin_id, admin_name, action, target_user_id, payout_id, amount, details, timestamp)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ''', (call.from_user.id, call.from_user.first_name, "reject_payout", user_id, payout_id, amount,
          f"Rejected payout #{payout_id} of ₹{amount}", datetime.now().isoformat()))
    
    conn.commit()
    conn.close()
    
    try:
        bot.send_message(user_id,
            f"❌ Payout Rejected\n\n"
            f"Your payout request (#{payout_id}) has been rejected.\n"
            f"Please contact {SUPPORT_USERNAME} for more information.")
    except:
        pass
    
    bot.answer_callback_query(call.id, f"✅ Payout #{payout_id} has been rejected.", show_alert=True)
    bot.delete_message(call.message.chat.id, call.message.message_id)

def show_admin_stats(call):
    conn = get_db_connection()
    if not conn:
        bot.edit_message_text("❌ Database error!", call.message.chat.id, call.message.message_id)
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM users')
    total_users = cursor.fetchone()[0]
    
    cursor.execute('SELECT stat_value FROM bot_stats WHERE stat_name = %s', ('total_accounts',))
    result = cursor.fetchone()
    total_accounts = result[0] if result else 0
    
    cursor.execute('SELECT stat_value FROM bot_stats WHERE stat_name = %s', ('confirmed_accounts',))
    result = cursor.fetchone()
    confirmed_accounts = result[0] if result else 0
    
    cursor.execute('SELECT stat_value FROM bot_stats WHERE stat_name = %s', ('pending_accounts',))
    result = cursor.fetchone()
    pending_accounts = result[0] if result else 0
    
    cursor.execute('SELECT stat_value FROM bot_stats WHERE stat_name = %s', ('rejected_accounts',))
    result = cursor.fetchone()
    rejected_accounts = result[0] if result else 0
    
    cursor.execute('SELECT stat_value FROM bot_stats WHERE stat_name = %s', ('pending_requests',))
    result = cursor.fetchone()
    pending_requests = result[0] if result else 0
    
    cursor.execute('SELECT stat_value FROM bot_stats WHERE stat_name = %s', ('pending_payouts',))
    result = cursor.fetchone()
    pending_payouts = result[0] if result else 0
    
    cursor.execute('SELECT stat_value FROM bot_stats WHERE stat_name = %s', ('total_payouts',))
    result = cursor.fetchone()
    total_payouts = result[0] if result else 0
    
    cursor.execute('SELECT COALESCE(SUM(amount), 0) FROM tasks WHERE status = %s', ('approved',))
    total_paid = cursor.fetchone()[0] or 0
    
    cursor.execute('SELECT COALESCE(SUM(amount), 0) FROM payouts WHERE status = %s', ('completed',))
    total_payout_amount = cursor.fetchone()[0] or 0
    
    cursor.execute('SELECT COUNT(DISTINCT email) FROM tasks')
    unique_emails = cursor.fetchone()[0]
    
    conn.close()
    
    stats_text = f"""
📊 Bot Statistics

👥 Total Users: {total_users}
📧 Unique Emails Submitted: {unique_emails}

📋 Account Statistics
• Total Accounts Submitted: {total_accounts}
• ✅ Confirmed Accounts: {confirmed_accounts}
• ⏳ Pending Accounts: {pending_accounts}
• ❌ Rejected Accounts: {rejected_accounts}
• 📋 Pending Requests: {pending_requests}

💸 Payouts
• Pending Payouts: {pending_payouts}
• Total Payouts Processed: {total_payouts}
• Total Payout Amount: ₹{total_payout_amount:.2f}

💰 Financials
• Total Paid to Users: ₹{total_paid:.2f}
• Reward Per Account: ₹{TASK_REWARD}
• Minimum Payout: ₹{MINIMUM_PAYOUT}

📈 Confirmation Rate
• {(confirmed_accounts/total_accounts*100) if total_accounts > 0 else 0:.1f}% of accounts confirmed

Support: {SUPPORT_USERNAME}
"""
    
    bot.edit_message_text(stats_text, call.message.chat.id, call.message.message_id)

def show_admin_logs(call):
    conn = get_db_connection()
    if not conn:
        bot.edit_message_text("❌ Database error!", call.message.chat.id, call.message.message_id)
        return
    
    cursor = conn.cursor()
    cursor.execute('''
        SELECT timestamp, admin_name, action, target_user_id, amount, details
        FROM admin_logs 
        ORDER BY timestamp DESC 
        LIMIT 20
    ''')
    logs = cursor.fetchall()
    conn.close()
    
    if not logs:
        bot.edit_message_text(f"No admin logs found.\n\nSupport: {SUPPORT_USERNAME}", 
                             call.message.chat.id, call.message.message_id)
        return
    
    response = "📜 Recent Admin Logs\n\n"
    for log in logs[:15]:
        timestamp, admin, action, target, amount, details = log
        response += f"• {timestamp[:16]}\n  Admin: {admin}\n  Action: {action}\n  {details}\n\n"
    
    if len(logs) > 15:
        response += f"\nShowing last 15 of {len(logs)} logs"
    
    response += f"\n\nSupport: {SUPPORT_USERNAME}"
    
    bot.edit_message_text(response, call.message.chat.id, call.message.message_id)

def ask_for_broadcast(call):
    msg = bot.send_message(call.message.chat.id, 
        f"📢 Broadcast Message\n\nPlease enter the message you want to send to all users:\n\n(Type /cancel to cancel)\n\nSupport: {SUPPORT_USERNAME}")
    bot.register_next_step_handler(msg, send_broadcast, call.from_user.id)
    bot.delete_message(call.message.chat.id, call.message.message_id)

def send_broadcast(message, admin_id):
    if message.text == '/cancel':
        bot.send_message(message.chat.id, "❌ Broadcast cancelled.")
        return
    
    broadcast_text = message.text
    
    conn = get_db_connection()
    if not conn:
        bot.send_message(message.chat.id, "❌ Database error!")
        return
    
    cursor = conn.cursor()
    cursor.execute('SELECT user_id FROM users')
    users = cursor.fetchall()
    conn.close()
    
    success_count = 0
    fail_count = 0
    
    status_msg = bot.send_message(message.chat.id, "📢 Sending broadcast message to all users...")
    
    for user in users:
        try:
            bot.send_message(user[0], 
                f"📢 Announcement from Admin\n\n{broadcast_text}\n\n- Admin Team\n\nSupport: {SUPPORT_USERNAME}")
            success_count += 1
            time.sleep(0.05)
        except:
            fail_count += 1
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO admin_logs (admin_id, admin_name, action, details, timestamp)
            VALUES (%s, %s, %s, %s, %s)
        ''', (admin_id, message.from_user.first_name, "broadcast", 
              f"Broadcast to {success_count} users: {broadcast_text[:100]}", datetime.now().isoformat()))
        conn.commit()
        conn.close()
    
    bot.edit_message_text(
        f"✅ Broadcast completed!\n\n"
        f"✅ Sent to: {success_count} users\n"
        f"❌ Failed: {fail_count} users\n\nSupport: {SUPPORT_USERNAME}",
        status_msg.chat.id, status_msg.message_id)

# Error handler for unknown messages
@bot.message_handler(func=lambda message: True)
def handle_all_messages(message):
    if not message.text.startswith('/') and message.text not in ["📝 SUBMIT YOUR ACCOUNT", "💰 BALANCE", "📊 MY STATS", "❓ HELP", "👑 ADMIN PANEL"]:
        bot.send_message(message.chat.id, 
            f"❓ Unknown command. Please use the buttons below or type /help for assistance.\n\nSupport: {SUPPORT_USERNAME}",
            reply_markup=get_main_keyboard() if not is_admin(message.from_user.id) else get_admin_keyboard())

# Main function
if __name__ == '__main__':
    init_db()
    logger.info("Bot is starting on Railway with PostgreSQL...")
    logger.info(f"Database URL: {'Connected' if DATABASE_URL else 'Not found'}")
    
    try:
        bot.infinity_polling(timeout=10, long_polling_timeout=5)
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Bot error: {e}")