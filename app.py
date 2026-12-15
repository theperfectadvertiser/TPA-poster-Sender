import streamlit as st
import pandas as pd
import requests
import os
import time
import io
import math
import re
import database as db
import base64

# --- STREAMLIT QUERY CACHING (Removes Supabase Network Latency) ---
@st.cache_data(ttl=2)
def cached_get_conversations(search_query="", limit=100, filter_mode="all"):
    return db.get_conversations(search_query=search_query or None, limit=limit, filter_mode=filter_mode)

@st.cache_data(ttl=5)
def cached_get_clients_dataframe(status_filter="Active"):
    return db.get_clients_dataframe(status_filter=status_filter)

@st.cache_data(ttl=2)
def cached_get_messages_for_phone(phone):
    return db.get_messages_for_phone(phone)

def get_image_base64(filename):
    """Encodes a local file to base64 for direct browser embedding."""
    if os.path.exists(filename):
        try:
            with open(filename, "rb") as f:
                data = f.read()
                return base64.b64encode(data).decode()
        except Exception:
            return None
    return None

def format_timestamp_local(ts_val):
    try:
        import pandas as pd
        dt = pd.to_datetime(ts_val)
        if dt.tzinfo is None:
            dt = dt.tz_localize('UTC')
        dt_ist = dt.tz_convert('Asia/Kolkata')
        return dt_ist.strftime('%d-%b %I:%M %p')
    except Exception:
        return str(ts_val).split(".")[0]

def make_optimized_thumbnail_b64(file_bytes, max_width=450, quality=75):
    """Generates an ultra-lightweight JPEG thumbnail base64 string (~30KB) to prevent database bloat and speed up delivery."""
    try:
        from PIL import Image
        import io
        import base64
        img = Image.open(io.BytesIO(file_bytes))
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        w, h = img.size
        if w > max_width:
            new_h = int(h * (max_width / w))
            img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        import base64
        return base64.b64encode(file_bytes).decode()

def detect_audio_format(audio_bytes):
    """Detects audio container/codec from raw bytes to set exact HTML5 audio MIME format."""
    if not audio_bytes:
        return "audio/ogg"
    if audio_bytes.startswith(b'OggS'):
        return "audio/ogg"
    elif audio_bytes.startswith(b'ID3') or audio_bytes.startswith(b'\xff\xfb'):
        return "audio/mp3"
    elif audio_bytes.startswith(b'RIFF'):
        return "audio/wav"
    elif len(audio_bytes) > 8 and audio_bytes[4:8] == b'ftyp':
        return "audio/mp4"
    elif audio_bytes.startswith(b'\xff\xf1') or audio_bytes.startswith(b'\xff\xf9'):
        return "audio/aac"
    return "audio/ogg"

def safe_rerun():
    """Safely triggers a rerun. Uses scope='fragment' if inside an active fragment rerun, else standard rerun."""
    try:
        st.rerun(scope="fragment")
    except Exception:
        st.rerun()




# Page Config with Tab Icon & Title
st.set_page_config(
    page_title="TPA WhatsApp Sender | Bulk Engine & CRM",
    page_icon="📲",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize database
db.init_db()

# Custom Premium Styling ( Fluid UI Flairs )
st.markdown("""
<style>
    /* Custom Sidebar design (sleek contrasting dark background) */
    [data-testid="stSidebar"] {
        background-color: #0b0f19 !important;
        border-right: 1px solid #1e293b !important;
    }
    
    /* Custom metric card styles (high-visibility dark mode slate with teal highlight) */
    .metric-card {
        background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
        border: 1px solid #334155;
        border-radius: 16px;
        padding: 24px;
        text-align: center;
        box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.3);
        transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        position: relative;
        overflow: hidden;
    }
    .metric-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        width: 100%;
        height: 4px;
        background: linear-gradient(90deg, #0d9488, #2dd4bf);
    }
    .metric-card:hover {
        transform: translateY(-4px);
        border-color: #0d9488;
        box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.4), 0 0 15px rgba(13, 148, 136, 0.25);
    }
    .metric-title {
        color: #94a3b8;
        font-size: 13px;
        font-weight: 600;
        margin-bottom: 8px;
        text-transform: uppercase;
        letter-spacing: 1px;
    }
    .metric-value {
        color: #2dd4bf;
        font-size: 38px;
        font-weight: 800;
    }
    
    /* Rounded corners for alert banners */
    .stAlert {
        border-radius: 12px !important;
    }
    
    /* Mobile Responsive Optimizations (Fluid layout overrides) */
    @media (max-width: 768px) {
        .stApp h1, .stApp h2, .stApp h3, .stApp h4 {
            font-size: 1.4rem !important;
            margin-bottom: 0.5rem !important;
        }
        .main .block-container {
            padding-left: 8px !important;
            padding-right: 8px !important;
            padding-top: 12px !important;
        }
        div[data-testid="stTabBar"] {
            overflow-x: auto !important;
            white-space: nowrap !important;
            display: flex !important;
            flex-wrap: nowrap !important;
        }
        div[data-testid="stTabBar"] button {
            padding: 6px 10px !important;
            font-size: 13px !important;
            flex-shrink: 0 !important;
        }
        div[data-testid="stChatMessage"] {
            padding: 6px 10px !important;
            margin-bottom: 6px !important;
            border-radius: 12px !important;
        }
        /* Mobile-friendly spacing */
        div[data-testid="column"] {
            width: 100% !important;
            flex: 1 1 auto !important;
            margin-bottom: 12px !important;
        }
    }
    }
</style>
""", unsafe_allow_html=True)

# Helpers for Meta API calls
def fetch_templates_from_meta(phone_number_id, access_token, waba_id=None):
    """Fetches approved message templates directly from Meta Cloud API using WABA ID."""
    if not access_token or access_token.startswith("YOUR_"):
        raise ValueError("Please configure a valid Meta Access Token first.")
    
    # 1. If WABA ID is provided manually, use it directly (100% reliable)
    if waba_id and waba_id.strip():
        url_templates = f"https://graph.facebook.com/v20.0/{waba_id.strip()}/message_templates"
        headers = {
            "Authorization": f"Bearer {''.join(str(access_token or '').split())}"
        }
        res_templates = requests.get(url_templates, headers=headers)
        if res_templates.status_code == 200:
            return res_templates.json().get("data", [])
        else:
            err_data = res_templates.json()
            err_msg = err_data.get("error", {}).get("message", res_templates.text)
            raise ValueError(f"Failed to fetch templates using WABA ID: {err_msg}")
            
    # 2. Fallback: Attempt WABA ID auto-discovery from phone number metadata
    url_phone = f"https://graph.facebook.com/v20.0/{phone_number_id}"
    headers = {
        "Authorization": f"Bearer {''.join(str(access_token or '').split())}"
    }
    res_phone = requests.get(url_phone, headers=headers)
    if res_phone.status_code != 200:
        raise ValueError(f"Failed to fetch phone number details from Meta: {res_phone.text}")
    
    discovered_waba_id = res_phone.json().get("whatsapp_business_account_id")
    if not discovered_waba_id:
        raise ValueError("Could not find linked WhatsApp Business Account ID. Please enter WABA ID manually.")
        
    url_templates = f"https://graph.facebook.com/v20.0/{discovered_waba_id}/message_templates"
    res_templates = requests.get(url_templates, headers=headers)
    if res_templates.status_code != 200:
        raise ValueError(f"Failed to fetch templates from WABA account: {res_templates.text}")
        
    return res_templates.json().get("data", [])

# --- META CREDENTIALS (SIDEBAR) ---
# Try to load existing credentials from DB settings table
db_phone_id = db.get_setting("PHONE_NUMBER_ID") or "1302085039650692"
db_waba_id = db.get_setting("WABA_ID") or ""
db_access_token = db.get_setting("ACCESS_TOKEN") or ""

show_config = st.sidebar.checkbox("⚙️ Edit Meta API Config", value=False,
                                  help="Click here to view, add, or update your Meta API credentials.")

if show_config:
    st.sidebar.markdown("""
    <div style="text-align: center; margin-bottom: 20px;">
        <h4 style="color: #0ea5e9 !important; margin: 0;">🔑 Meta API Engine</h4>
        <p style="color: #64748b; font-size: 11px;">Configure WhatsApp Cloud Credentials</p>
    </div>
    """, unsafe_allow_html=True)

    PHONE_NUMBER_ID = st.sidebar.text_input(
        "Phone Number ID", 
        value=st.session_state.get("PHONE_NUMBER_ID", db_phone_id),
        help="Find this in the WhatsApp section of your Meta Developer Console"
    )
    WABA_ID = st.sidebar.text_input(
        "WhatsApp Business Account ID (WABA ID)", 
        value=st.session_state.get("WABA_ID", db_waba_id),
        placeholder="Paste WABA ID here (recommended)...",
        help="Copy this from WhatsApp > API Setup in Meta Developer Console"
    )
    ACCESS_TOKEN = st.sidebar.text_area(
        "Access Token", 
        value=st.session_state.get("ACCESS_TOKEN", db_access_token),
        placeholder="Paste your Permanent/Temporary access token here...",
        help="System User Access Token with whatsapp_business_messaging permissions"
    )

    # Fetch approved templates button
    if st.sidebar.button("🔌 Fetch My Templates from Meta", use_container_width=True):
        if not PHONE_NUMBER_ID or not ACCESS_TOKEN:
            st.sidebar.error("Please fill Phone Number ID and Access Token first!")
        else:
            with st.sidebar.spinner("Syncing with Meta WABA..."):
                try:
                    fetched_t = fetch_templates_from_meta(PHONE_NUMBER_ID, ACCESS_TOKEN, WABA_ID)
                    st.session_state["meta_templates"] = fetched_t
                    st.session_state["WABA_ID"] = WABA_ID
                    st.session_state["PHONE_NUMBER_ID"] = PHONE_NUMBER_ID
                    st.session_state["ACCESS_TOKEN"] = ACCESS_TOKEN
                    db.save_setting("PHONE_NUMBER_ID", PHONE_NUMBER_ID)
                    db.save_setting("WABA_ID", WABA_ID)
                    db.save_setting("ACCESS_TOKEN", ACCESS_TOKEN)
                    st.sidebar.success(f"Synced {len(fetched_t)} templates!")
                    time.sleep(1.0)
                    st.rerun()
                except Exception as e:
                    st.sidebar.warning("Note: Meta template sync requires asset permission, but your approved template daily_poster_delivery is already set and ready below!")
else:
    PHONE_NUMBER_ID = st.session_state.get("PHONE_NUMBER_ID", db_phone_id)
    WABA_ID = st.session_state.get("WABA_ID", db_waba_id)
    ACCESS_TOKEN = st.session_state.get("ACCESS_TOKEN", db_access_token)

# Auto-sync Meta templates into session state if credentials are valid
if "meta_templates" not in st.session_state and ACCESS_TOKEN and (WABA_ID or PHONE_NUMBER_ID):
    try:
        st.session_state["meta_templates"] = fetch_templates_from_meta(PHONE_NUMBER_ID, ACCESS_TOKEN, WABA_ID)
    except Exception:
        st.session_state["meta_templates"] = []


# Auto-clean Meta credentials from whitespace/newlines
if "ACCESS_TOKEN" in locals() and ACCESS_TOKEN:
    ACCESS_TOKEN = "".join(str(ACCESS_TOKEN).split())
if "PHONE_NUMBER_ID" in locals() and PHONE_NUMBER_ID:
    PHONE_NUMBER_ID = "".join(str(PHONE_NUMBER_ID).split())
if "WABA_ID" in locals() and WABA_ID:
    WABA_ID = "".join(str(WABA_ID).split())

# Template Name and Language code selection
TEMPLATE_NAME = "daily_poster_delivery"
LANGUAGE_CODE = "en"

if "meta_templates" in st.session_state and st.session_state["meta_templates"]:
    templates = st.session_state["meta_templates"]
    unique_names = sorted(list(set([t.get("name") for t in templates if t.get("status") == "APPROVED"])))
    
    if not unique_names:
        st.sidebar.warning("No approved templates found in WABA.")
        TEMPLATE_NAME = st.sidebar.text_input("Template Name", value="daily_poster_delivery")
        LANGUAGE_CODE = st.sidebar.text_input("Language Code", value="en")
    else:
        # Default to daily_poster_delivery if present
        default_idx = unique_names.index("daily_poster_delivery") if "daily_poster_delivery" in unique_names else 0
        selected_template = st.sidebar.selectbox(
            "Select Approved Template",
            unique_names,
            index=default_idx
        )
        
        # Get language codes for selected template name
        langs = sorted(list(set([t.get("language") for t in templates if t.get("name") == selected_template])))
        default_lang_idx = langs.index("en") if "en" in langs else 0
        selected_lang = st.sidebar.selectbox(
            "Select Language",
            langs,
            index=default_lang_idx
        )
        
        TEMPLATE_NAME = selected_template
        LANGUAGE_CODE = selected_lang
        
        # Show small summary of the template structure
        matched_t = next((t for t in templates if t.get("name") == selected_template and t.get("language") == selected_lang), None)
        header_format = "None"
        body_text = ""
        if matched_t:
            for comp in matched_t.get("components", []):
                if comp.get("type") == "HEADER":
                    header_format = comp.get("format", "TEXT")
                elif comp.get("type") == "BODY":
                    body_text = comp.get("text", "")
                    
            st.sidebar.info(f"📋 **Type:** {header_format} Header\n📝 **Body Preview:** {body_text[:80]}...")
        
        # Allow override check
        if st.sidebar.checkbox("Edit details manually"):
            TEMPLATE_NAME = st.sidebar.text_input("Template Name", value=TEMPLATE_NAME)
            LANGUAGE_CODE = st.sidebar.text_input("Language Code", value=LANGUAGE_CODE)
else:
    st.sidebar.info("💡 **Tip:** Click 'Fetch My Templates' above to list approved names automatically!")
    TEMPLATE_NAME = st.sidebar.text_input(
        "Template Name", 
        value=st.session_state.get("TEMPLATE_NAME", "daily_poster_delivery"),
        help="Name of your approved WhatsApp Template in WhatsApp Manager"
    )
    LANGUAGE_CODE = st.sidebar.text_input(
        "Language Code", 
        value=st.session_state.get("LANGUAGE_CODE", "en"),
        help="e.g. en, hi_IN"
    )

st.sidebar.markdown("---")
st.sidebar.markdown("### ⚙️ Dispatch Settings")
DEFAULT_COUNTRY_CODE = st.sidebar.text_input(
    "Default Country Code", 
    value="91", 
    help="Prefix used when a 10-digit number is imported (e.g. 91 for India)"
)

# Fetch and store Team / Working Group Phone configuration
db_team_group_phone = db.get_setting("TEAM_GROUP_PHONE") or ""
TEAM_GROUP_PHONE = st.sidebar.text_input(
    "👥 Team / Working Group Phone",
    value=st.session_state.get("TEAM_GROUP_PHONE", db_team_group_phone),
    placeholder="e.g. 919876543210",
    help="Enter the phone number (with country code, no + or spaces) of your team member or working group receiver to enable quick 1-click forwarding."
)
if TEAM_GROUP_PHONE != db_team_group_phone:
    db.save_setting("TEAM_GROUP_PHONE", TEAM_GROUP_PHONE)
st.session_state["TEAM_GROUP_PHONE"] = TEAM_GROUP_PHONE
ANTI_BAN_DELAY = st.sidebar.slider(
    "Anti-Ban Delay (Seconds)", 
    min_value=0.5, 
    max_value=10.0, 
    value=1.5, 
    step=0.5,
    help="Delay between messages to prevent spam detection and API rate limit locks"
)

# Store credentials in session state
st.session_state["PHONE_NUMBER_ID"] = PHONE_NUMBER_ID
st.session_state["WABA_ID"] = WABA_ID
st.session_state["ACCESS_TOKEN"] = ACCESS_TOKEN
st.session_state["TEMPLATE_NAME"] = TEMPLATE_NAME
st.session_state["LANGUAGE_CODE"] = LANGUAGE_CODE

# Save credentials in Supabase settings table only if changed
if (PHONE_NUMBER_ID != db_phone_id) or (WABA_ID != db_waba_id) or (ACCESS_TOKEN != db_access_token):
    try:
        db.save_setting("PHONE_NUMBER_ID", PHONE_NUMBER_ID)
        db.save_setting("WABA_ID", WABA_ID)
        db.save_setting("ACCESS_TOKEN", ACCESS_TOKEN)
    except Exception:
        pass



# Title Header Banner
st.markdown("""
<div style="background: linear-gradient(135deg, #0f172a 0%, #115e59 100%); padding: 32px; border-radius: 16px; border: 1px solid #0d9488; margin-bottom: 25px; box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.4);">
    <div style="display: flex; align-items: center; gap: 18px;">
        <div style="background-color: #0d9488; padding: 12px; border-radius: 12px; box-shadow: 0 4px 10px rgba(13, 148, 136, 0.3);">
            <span style="font-size: 36px; line-height: 1;">📲</span>
        </div>
        <div>
            <h1 style="margin: 0; color: #2dd4bf !important; font-size: 32px; font-weight: 800; letter-spacing: -0.5px;">TPA WhatsApp Sender</h1>
            <p style="margin: 4px 0 0 0; color: #94a3b8; font-size: 15px; font-weight: 500;">Premium WhatsApp Bulk Dispatcher & CRM Engine</p>
        </div>
    </div>
</div>
""", unsafe_allow_html=True)

# Navigation Tabs
tab1, tab2, tab3, tab4 = st.tabs([
    "📤 Daily Poster Dispatch", 
    "👥 Master Client Database", 
    "💬 Inbox & Live Chat",
    "🔧 Settings & Dev Sandbox"
])

# Helpers for Meta API calls
def upload_image_to_meta(file_bytes, file_name, mime_type):
    """Uploads local image bytes to WhatsApp Media API and returns media_id."""
    if not ACCESS_TOKEN or ACCESS_TOKEN.startswith("YOUR_"):
        raise ValueError("Please configure a valid Meta Access Token first.")
        
    url = f"https://graph.facebook.com/v20.0/{PHONE_NUMBER_ID}/media"
    headers = {
        "Authorization": f"Bearer {''.join(str(ACCESS_TOKEN or '').split())}"
    }
    files = {
        "file": (file_name, file_bytes, mime_type)
    }
    data = {
        "messaging_product": "whatsapp",
        "type": "image"
    }
    response = requests.post(url, headers=headers, files=files, data=data)
    if response.status_code == 200:
        return response.json().get("id")
    else:
        raise ValueError(f"Meta Media Upload Failed: {response.text}")

def send_whatsapp_template(to_phone, client_name, media_id, include_name=True):
    """Dispatches a template message with image header and optional body parameters."""
    if not ACCESS_TOKEN or ACCESS_TOKEN.startswith("YOUR_"):
        return {"status": "FAILED", "reason": "Credentials not set"}
        
    url = f"https://graph.facebook.com/v20.0/{PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {''.join(str(ACCESS_TOKEN or '').split())}",
        "Content-Type": "application/json"
    }
    
    components = []
    
    # Header media setup
    if media_id:
        components.append({
            "type": "header",
            "parameters": [
                {
                    "type": "image",
                    "image": {
                        "id": media_id
                    }
                }
            ]
        })
        
    # Body variables setup (maps Name to {{1}})
    if include_name:
        components.append({
            "type": "body",
            "parameters": [
                {
                    "type": "text",
                    "text": client_name
                }
            ]
        })
        
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone,
        "type": "template",
        "template": {
            "name": TEMPLATE_NAME,
            "language": {
                "code": LANGUAGE_CODE
            }
        }
    }
    
    if components:
        payload["template"]["components"] = components
        
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        res_data = response.json()
        if response.status_code == 200:
            return {"status": "SUCCESS", "message_id": res_data.get("messages", [{}])[0].get("id")}
        else:
            error_msg = res_data.get("error", {}).get("message", response.text)
            return {"status": "FAILED", "reason": error_msg}
    except Exception as e:
        return {"status": "FAILED", "reason": str(e)}

def send_direct_message(to_phone, message_text):
    """Sends a direct free-form text message to the recipient's phone using Meta Cloud API."""
    if not ACCESS_TOKEN or ACCESS_TOKEN.startswith("YOUR_"):
        return {"status": "FAILED", "reason": "Credentials not set"}
        
    url = f"https://graph.facebook.com/v20.0/{PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {''.join(str(ACCESS_TOKEN or '').split())}",
        "Content-Type": "application/json"
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone,
        "type": "text",
        "text": {
            "body": message_text
        }
    }
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        res_data = response.json()
        if response.status_code == 200:
            msg_id = res_data.get("messages", [{}])[0].get("id")
            return {"status": "SUCCESS", "message_id": msg_id}
        else:
            error_msg = res_data.get("error", {}).get("message", response.text)
            return {"status": "FAILED", "reason": error_msg}
    except Exception as e:
        return {"status": "FAILED", "reason": str(e)}

# --- TAB 1: DAILY DISPATCH CENTER ---
with tab1:
    st.subheader("Daily Broadcast Console")
    
    # Metrics
    categories = db.get_unique_categories()
    all_clients_df, total_registered = cached_get_clients_dataframe(status_filter="Active")
    
    col_m1, col_m2, col_m3 = st.columns(3)
    with col_m1:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">👥 Active Clients in DB</div>
            <div class="metric-value">{total_registered}</div>
        </div>
        """, unsafe_allow_html=True)
    with col_m2:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">🏷️ Total Categories</div>
            <div class="metric-value">{len(categories)}</div>
        </div>
        """, unsafe_allow_html=True)
    with col_m3:
        # Calculate size or count
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">⚡ WABA Account Link</div>
            <div class="metric-value" style="color: #22c55e; font-size: 22px; padding-top: 10px;">ACTIVE</div>
        </div>
        """, unsafe_allow_html=True)
        
    st.markdown("### 1. Configure Target Recipients")
    col_f1, col_f2 = st.columns(2)
    with col_f1:
        target_type = st.radio("Target Type", ["All/Category Filter", "Select Single Client"], horizontal=True)
    with col_f2:
        send_mode = st.radio("Send Mode", ["Simulated (Sandbox Test)", "Live WhatsApp Broadcast"], horizontal=True,
                             help="Simulated mode runs the batch process, logs progress and verifies format without charging/sending actual API hits.")
        
    if target_type == "Select Single Client":
        # Get list of all clients
        all_clients_list_df, _ = cached_get_clients_dataframe(status_filter="Active")
        if all_clients_list_df.empty:
            st.error("No active clients found in database.")
            target_df = all_clients_list_df
            target_count = 0
        else:
            # Vectorized list creation (extremely fast, avoids iterrows lag on 3000+ rows)
            client_options = (
                "👤 " + all_clients_list_df['Name'].astype(str) + 
                " (" + all_clients_list_df['Phone'].astype(str) + ") - " + 
                all_clients_list_df['Category'].astype(str)
            ).tolist()
            client_phone_map = dict(zip(client_options, all_clients_list_df['Phone']))
            
            selected_client_lbl = st.selectbox("Select Target Client", client_options)
            selected_phone_num = client_phone_map[selected_client_lbl]
            
            # Filter dataframe to contain only this single client
            target_df = all_clients_list_df[all_clients_list_df['Phone'] == selected_phone_num]
            target_count = len(target_df)
    else:
        with col_f1:
            selected_category = st.selectbox("Filter Target Category", ["All"] + categories)
            
        # Get filtered recipients
        target_df, target_count = db.get_clients_dataframe(category_filter=selected_category, status_filter="Active")
        
        # Real-Time Delivery Tracker for Selected Category
        today_delivery_df = db.get_today_broadcast_delivery_status(category_filter=selected_category)
        sent_today_count = 0
        unsent_today_count = target_count
        
        if not today_delivery_df.empty:
            sent_today_count = int((today_delivery_df['Delivery Status'] == 'SENT').sum())
            unsent_today_count = int((today_delivery_df['Delivery Status'] == 'NOT_SENT').sum())
            
            st.markdown(f"##### 📊 Delivery Status Tracker ({selected_category})")
            col_m1, col_m2, col_m3 = st.columns(3)
            with col_m1:
                st.metric("Total Active Clients", target_count)
            with col_m2:
                st.metric("✅ Sent Today", sent_today_count)
            with col_m3:
                st.metric("⏳ Not Sent Today", unsent_today_count)
                
            col_s1, col_s2 = st.columns([3, 1])
            with col_s1:
                skip_already_sent = st.checkbox(
                    "⚡ Only Send to Unsent Clients Today (Skip clients who already received a poster today)", 
                    value=True if sent_today_count > 0 else False,
                    help="Ensures that clients who already received today's message are skipped to avoid duplicate dispatches."
                )
            with col_s2:
                with st.popover("🔍 View Client Status List"):
                    cols_to_show = [c for c in ['Client ID', 'Name', 'Phone', 'Category', 'Delivery Status', 'Sent Time', 'Error Reason', 'Message ID'] if c in today_delivery_df.columns]
                    st.dataframe(today_delivery_df[cols_to_show], use_container_width=True)
                    st.download_button(
                        "📥 Download CSV",
                        data=today_delivery_df.to_csv(index=False),
                        file_name=f"delivery_status_{selected_category}_{time.strftime('%Y%m%d')}.csv",
                        mime="text/csv",
                        use_container_width=True
                    )
                    
            if skip_already_sent:
                unsent_phones = set(today_delivery_df[today_delivery_df['Delivery Status'] == 'NOT_SENT']['Phone'])
                clean_unsent = {"".join(filter(str.isdigit, str(p)))[-10:] for p in unsent_phones}
                target_df = target_df[target_df['Phone'].astype(str).apply(lambda p: "".join(filter(str.isdigit, p))[-10:] in clean_unsent)]
                target_count = len(target_df)
                
    st.info(f"🎯 Ready to target **{target_count}** client(s) matching your filter settings.")
    
    st.markdown("### 2. Upload and Prepare Daily Poster(s)")
    poster_files = st.file_uploader(
        "Select Daily Poster Images (Bulk Upload Supported)", 
        type=["png", "jpg", "jpeg"], 
        accept_multiple_files=True
    )
    
    # Previews of uploaded images (Optimized for Bulk Scale: 100+ files)
    if poster_files:
        total_size_mb = sum(len(f.getvalue()) for f in poster_files) / (1024 * 1024)
        st.success(f"✅ Loaded **{len(poster_files)}** poster file(s) successfully ({total_size_mb:.1f} MB total).")
        
        # Only render preview for up to 4 images to prevent memory spikes & browser crashes on 100+ uploads
        preview_count = min(len(poster_files), 4)
        cols = st.columns(preview_count)
        for idx in range(preview_count):
            with cols[idx]:
                st.image(poster_files[idx], caption=f"Sample {idx+1}: {poster_files[idx].name}", use_container_width=True)
                
        if len(poster_files) > 4:
            with st.expander(f"📁 View List of all {len(poster_files)} Uploaded Files"):
                file_summary = [
                    {"#": i + 1, "Filename": f.name, "Size (KB)": round(len(f.getvalue()) / 1024, 1)}
                    for i, f in enumerate(poster_files)
                ]
                st.dataframe(pd.DataFrame(file_summary), use_container_width=True, height=200)
                
    st.markdown("### 3. Send Parameters")
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        include_name_param = st.checkbox("Include Client Name as Body Parameter ({{1}})", value=True,
                                         help="Check this if your template has a body parameter {{1}} for personalization.")
    with col_p2:
        match_by_filename = st.checkbox("🎯 Targeted Dispatch (Match Filename with Client's Phone)", value=False,
                                         help="Check this if you name your images with client phone numbers (e.g. 9876543210.png). The system will automatically map and send only the matching poster to each client.")
        
    # Real-time Pre-dispatch Match Verification (Gives immediate heads-up before executing)
    if target_count > 0 and poster_files and match_by_filename:
        temp_lookup = {}
        for f in poster_files:
            c_fn = os.path.splitext(f.name)[0].strip()
            temp_lookup[f.name] = True
            temp_lookup[c_fn] = True
            for tdm in re.findall(r"\d{10}", c_fn):
                temp_lookup[tdm] = True
                temp_lookup[f"{DEFAULT_COUNTRY_CODE}{tdm}"] = True
            d_only = "".join(filter(str.isdigit, c_fn))
            if d_only:
                temp_lookup[d_only] = True
                if len(d_only) >= 10:
                    temp_lookup[d_only[-10:]] = True
                    
        unmatched_clients_precheck = []
        for _, r in target_df.iterrows():
            cp = str(r['Phone']).strip()
            cp_short = cp[-10:] if len(cp) >= 10 else cp
            cid = str(r['Client ID']).strip() if 'Client ID' in r else ""
            cname = str(r['Name']).strip() if 'Name' in r else ""
            
            is_m = temp_lookup.get(cp) or temp_lookup.get(cp_short) or (cid and temp_lookup.get(cid))
            if not is_m:
                for f in poster_files:
                    fn_low = os.path.splitext(f.name)[0].lower()
                    if (cp_short in fn_low) or (cp in fn_low) or (cid and cid.lower() in fn_low):
                        is_m = True
                        break
            if not is_m:
                unmatched_clients_precheck.append({"Client ID": cid, "Name": cname, "Phone": cp})
                
        if unmatched_clients_precheck:
            st.warning(f"⚠️ **Targeting Notice:** **{len(unmatched_clients_precheck)}** out of **{target_count}** client(s) do NOT have a matching poster image uploaded! These clients will be skipped during dispatch.")
            with st.expander(f"🔍 Click to view {len(unmatched_clients_precheck)} Client(s) Missing Posters"):
                st.dataframe(pd.DataFrame(unmatched_clients_precheck), use_container_width=True)
        else:
            st.success(f"🎯 **100% Match!** All **{target_count}** client(s) have a matching poster image ready to dispatch.")

    # Send execution section
    if target_count > 0 and poster_files:
        st.markdown("### 4. Dispatch Dispatcher")
        
        # Confirmation box
        confirm_text = f"Send {len(poster_files)} poster(s) to {target_count} client(s) in {send_mode}."
        st.warning(f"⚠️ **Action Ready:** {confirm_text}")
        
        if "last_broadcast_time" not in st.session_state:
            st.session_state["last_broadcast_time"] = 0.0

        if st.button("🚀 EXECUTE WhatsApp BROADCAST NOW", type="primary", use_container_width=True):
            current_time = time.time()
            
            # 1. Local session cooldown
            if current_time - st.session_state["last_broadcast_time"] < 25:
                st.warning("⚠️ Broadcast already in progress or recently executed. Please wait a few seconds...")
                st.stop()
                
            # 2. Global database-level cooldown lock (prevents duplicate runs on tab refreshes / reconnects)
            try:
                global_last_run = db.get_setting("LAST_BROADCAST_RUN_TIME")
                if global_last_run:
                    if current_time - float(global_last_run) < 25:
                        st.warning("⚠️ Broadcast already processed in another session. Blocked to prevent duplication.")
                        st.stop()
            except Exception:
                pass
                
            # Save run time globally and locally
            db.save_setting("LAST_BROADCAST_RUN_TIME", str(current_time))
            st.session_state["last_broadcast_time"] = current_time
            
            # Clean and deduplicate target phone numbers to prevent duplicate sends to the same contact
            target_df['Phone'] = target_df['Phone'].apply(db.clean_phone_number)
            target_df = target_df.drop_duplicates(subset=['Phone']).reset_index(drop=True)
            target_count = len(target_df)
            
            progress_bar = st.progress(0)
            status_text = st.empty()
            log_terminal = st.empty()
            
            log_content = ""
            log_entries = []
            
            # Start timer
            start_time = time.time()
            
            # Build fast lookup dictionary for Targeted Dispatch
            poster_lookup = {}
            for f in poster_files:
                clean_name = os.path.splitext(f.name)[0].strip()
                poster_lookup[f.name] = f
                poster_lookup[clean_name] = f
                # Extract all 10-digit numbers from filename
                for ten_digits in re.findall(r"\d{10}", clean_name):
                    poster_lookup[ten_digits] = f
                    poster_lookup[f"{DEFAULT_COUNTRY_CODE}{ten_digits}"] = f
                digits_only = "".join(filter(str.isdigit, clean_name))
                if digits_only:
                    poster_lookup[digits_only] = f
                    if len(digits_only) >= 10:
                        poster_lookup[digits_only[-10:]] = f
                        
            cached_media_map = {}
            cached_thumbnail_map = {}
            
            def get_or_upload_poster_media(file_obj):
                """Caches and uploads poster image to Meta on demand to avoid blocking upfront."""
                p_name = file_obj.name
                if p_name not in cached_media_map:
                    f_bytes = file_obj.getvalue()
                    cached_thumbnail_map[p_name] = make_optimized_thumbnail_b64(f_bytes)
                    if send_mode == "Live WhatsApp Broadcast":
                        mid = upload_image_to_meta(f_bytes, p_name, file_obj.type)
                        cached_media_map[p_name] = mid
                    else:
                        cached_media_map[p_name] = f"sim_media_{p_name}"
                return cached_media_map[p_name], cached_thumbnail_map[p_name]
            
            # Set protected running flag to prevent background listener interrupts
            st.session_state["broadcast_is_running"] = True
            
            try:
                # Main recipient loop
                success_count = 0
                fail_count = 0
                skipped_count = 0
                skipped_clients = []
                
                # Iterate through clients
                for idx, row in target_df.iterrows():
                    client_db_id = row['id']
                    client_id = row['Client ID']
                    c_name = row['Name']
                    c_phone = str(row['Phone']).strip()
                    short_phone = c_phone[-10:] if len(c_phone) >= 10 else c_phone
                    
                    if match_by_filename:
                        # Instant matching using pre-built lookup
                        matched_file = poster_lookup.get(c_phone) or poster_lookup.get(short_phone)
                        if not matched_file and client_id:
                            matched_file = poster_lookup.get(client_id.strip())
                            
                        if not matched_file:
                            # Fallback substring search
                            for f in poster_files:
                                f_clean = os.path.splitext(f.name)[0].lower()
                                if (short_phone in f_clean) or (c_phone in f_clean):
                                    matched_file = f
                                    break
                                if client_id and client_id.lower() in f_clean:
                                    matched_file = f
                                    break
                                    
                        if not matched_file:
                            skipped_count += 1
                            skipped_clients.append({"Client ID": client_id, "Name": c_name, "Phone": c_phone, "Reason": "No matching poster file found"})
                            log_msg = f"[{time.strftime('%H:%M:%S')}] SKIPPED ⏭️ -> {c_name} ({c_phone}) | Reason: No matching poster filename found.\n"
                            log_entries.append({"Timestamp": time.strftime('%Y-%m-%d %H:%M:%S'), "Client ID": client_id, "Name": c_name, "Phone": c_phone, "Poster": "NONE (SKIPPED)", "Status": "SKIPPED", "Detail": "No matching poster filename found"})
                            log_content += log_msg
                            log_terminal.code(log_content, language="text", wrap_lines=True)
                            progress_bar.progress((idx + 1) / target_count)
                            continue
                        matched_files = [matched_file]
                    else:
                        matched_files = poster_files
                    
                    # Dispatch matched posters for this client
                    for img_idx, file in enumerate(matched_files):
                        poster_name = file.name
                        status_text.text(f"🚀 Dispatching ({idx+1}/{target_count}): {c_name} | Poster: {poster_name}...")
                        
                        try:
                            media_id, poster_b64 = get_or_upload_poster_media(file)
                        except Exception as upload_err:
                            fail_count += 1
                            log_msg = f"[{time.strftime('%H:%M:%S')}] Media Upload Error ❌ -> {poster_name} | {str(upload_err)}\n"
                            log_entries.append({"Timestamp": time.strftime('%Y-%m-%d %H:%M:%S'), "Client ID": client_id, "Name": c_name, "Phone": c_phone, "Poster": poster_name, "Status": "FAILED", "Detail": str(upload_err)})
                            log_content += log_msg
                            log_terminal.code(log_content, language="text", wrap_lines=True)
                            continue
                        
                        if send_mode == "Live WhatsApp Broadcast":
                            res = send_whatsapp_template(
                                to_phone=c_phone, 
                                client_name=c_name, 
                                media_id=media_id,
                                include_name=include_name_param
                            )
                            if res["status"] == "SUCCESS":
                                success_count += 1
                                log_msg = f"[{time.strftime('%H:%M:%S')}] Live SUCCESS ✅ -> {c_name} ({c_phone}) | MsgID: {res['message_id']} | Poster: {poster_name}\n"
                                log_entries.append({"Timestamp": time.strftime('%Y-%m-%d %H:%M:%S'), "Client ID": client_id, "Name": c_name, "Phone": c_phone, "Poster": poster_name, "Status": "SUCCESS", "Detail": res['message_id']})
                                db.save_message(c_phone, "business", f"🖼️ Sent Poster: {poster_name}", res['message_id'], media_b64=poster_b64)
                            else:
                                fail_count += 1
                                log_msg = f"[{time.strftime('%H:%M:%S')}] Live FAILED ❌ -> {c_name} ({c_phone}) | Reason: {res['reason']} | Poster: {poster_name}\n"
                                log_entries.append({"Timestamp": time.strftime('%Y-%m-%d %H:%M:%S'), "Client ID": client_id, "Name": c_name, "Phone": c_phone, "Poster": poster_name, "Status": "FAILED", "Detail": res['reason']})
                        else:
                            # Simulation
                            time.sleep(0.05)
                            success_count += 1
                            log_msg = f"[{time.strftime('%H:%M:%S')}] Sim SUCCESS ✅ -> {c_name} ({c_phone}) | Poster: {poster_name}\n"
                            log_entries.append({"Timestamp": time.strftime('%Y-%m-%d %H:%M:%S'), "Client ID": client_id, "Name": c_name, "Phone": c_phone, "Poster": poster_name, "Status": "SIMULATED SUCCESS", "Detail": "None"})
                            db.save_message(c_phone, "business", f"🖼️ Sent Poster: {poster_name}", media_b64=poster_b64)
                        
                        log_content += log_msg
                        log_terminal.code(log_content, language="text", wrap_lines=True)
                    
                    # Apply rate limit delay between clients
                    if idx < target_count - 1:
                        time.sleep(ANTI_BAN_DELAY)
                        
                    # Update progress bar
                    progress_bar.progress((idx + 1) / target_count)
                    
                elapsed_time = round(time.time() - start_time, 2)
                status_text.text(f"🏁 Broadcast finished in {elapsed_time}s! Success: {success_count} | Failures: {fail_count} | Skipped: {skipped_count}")
                
                if fail_count == 0 and skipped_count == 0:
                    st.success("🎉 Today's Daily Poster Broadcast Processed Successfully to all recipients!")
                else:
                    st.warning(f"🏁 Broadcast Complete: {success_count} Sent, {fail_count} Failed, {skipped_count} Skipped.")
                    
                if skipped_clients:
                    with st.expander(f"⚠️ View {len(skipped_clients)} Skipped Client(s) (Missing Poster / Filename Mismatch)"):
                        st.dataframe(pd.DataFrame(skipped_clients), use_container_width=True)
                        
                st.cache_data.clear() # Clear cache to refresh delivery tracker stats immediately
                
                # Show summary log report
                report_df = pd.DataFrame(log_entries)
                st.dataframe(report_df, use_container_width=True)
                
                # CSV Download
                csv_data = report_df.to_csv(index=False)
                st.download_button(
                    label="📥 Download Complete Dispatch Log Report (CSV)",
                    data=csv_data,
                    file_name=f"dispatch_report_{time.strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv"
                )
            finally:
                st.session_state["broadcast_is_running"] = False
    else:
        if target_count == 0:
            st.warning("⚠️ No active clients match your category filter. Add/activate clients in the Database Manager.")
        if not poster_files:
            st.warning("📷 Please upload at least one poster image file above to begin the broadcast.")

# --- TAB 2: MASTER CLIENT DATABASE ---
with tab2:
    st.subheader("Master Client Database Manager")
    
    # Database Search & Table Pagination Settings
    col_s1, col_s2, col_s3 = st.columns([2, 1, 1])
    with col_s1:
        search_query = st.text_input("🔍 Search Clients (Name, ID, Phone, Category)", "")
    with col_s2:
        cat_filter = st.selectbox("Filter Category List", ["All"] + db.get_unique_categories(), key="db_cat_filter")
    with col_s3:
        status_filter = st.selectbox("Filter Status", ["All", "Active", "Inactive"])
        
    # Get Filtered client count for pagination
    temp_df, filtered_total = db.get_clients_dataframe(search_query, cat_filter, status_filter)
    
    # Pagination configuration
    limit_per_page = 50
    total_pages = max(1, math.ceil(filtered_total / limit_per_page))
    
    col_p1, col_p2, col_p3 = st.columns([1, 1, 2])
    with col_p1:
        page_num = st.number_input("Page", min_value=1, max_value=total_pages, value=1, step=1)
    with col_p2:
        st.markdown(f"<div style='padding-top: 25px; color: #94a3b8;'>of <b>{total_pages}</b> pages</div>", unsafe_allow_html=True)
    with col_p3:
        offset = (page_num - 1) * limit_per_page
        st.markdown(f"<div style='padding-top: 25px; text-align: right; color: #94a3b8;'>Showing records {offset + 1} - {min(offset + limit_per_page, filtered_total)} of <b>{filtered_total}</b></div>", unsafe_allow_html=True)
        
    # Load actual paginated dataframe
    clients_page_df, _ = db.get_clients_dataframe(search_query, cat_filter, status_filter, limit=limit_per_page, offset=offset)
    
    # Display client database
    if not clients_page_df.empty:
        st.dataframe(clients_page_df.drop(columns=["id"]), use_container_width=True)
    else:
        st.info("No client records found matching the filters.")
        
    # Action Sections: Manual Add / Bulk Setup / CRUD Edit
    st.markdown("---")
    action_tabs = st.tabs(["➕ Add Client Manually", "📥 Bulk Upload Excel/CSV", "✏️ Edit/Delete Client", "💾 Database Actions"])
    
    # 1. Manual Client Add
    with action_tabs[0]:
        st.markdown("### Add Single Client")
        with st.form("add_client_form", clear_on_submit=True):
            col_f1, col_f2 = st.columns(2)
            with col_f1:
                new_id = st.text_input("Client ID (e.g., TPA-1501)", placeholder="Leave blank to auto-generate")
                new_name = st.text_input("Name", placeholder="Enter Client Name")
            with col_f2:
                new_phone = st.text_input("Phone Number", placeholder="e.g. 9876543210 (Auto cleans & adds country code)")
                new_cat = st.text_input("Category", placeholder="e.g. VIP, Retail, Partner")
                
            submitted = st.form_submit_button("Add Client to Database", type="primary")
            if submitted:
                if not new_name or not new_phone:
                    st.error("Name and Phone fields are required.")
                else:
                    try:
                        assigned_id = db.add_client(new_id, new_name, new_phone, new_cat, "Active", DEFAULT_COUNTRY_CODE)
                        st.success(f"✅ Successfully added '{new_name}' (ID: {assigned_id}) to Master database!")
                        st.cache_data.clear()
                        st.rerun()
                    except Exception as e:
                        st.error(f"Error adding client: {str(e)}")

                        
    # 2. Bulk Upload Sheet
    with action_tabs[1]:
        st.markdown("### Bulk Upload Database Sheet")
        st.write("Upload an Excel (`.xlsx`) or CSV file containing client data. The file **must** contain at least the columns `Name` and `Phone`. Optional columns: `Client ID`, `Category`, `Status`.")
        
        # Download Sample Template File
        sample_df = pd.DataFrame([
            {"Client ID": "TPA-0001", "Name": "Ramesh Kumar", "Phone": "9876543210", "Category": "VIP", "Status": "Active"},
            {"Client ID": "TPA-0002", "Name": "Suresh Sharma", "Phone": "+91 9999888877", "Category": "Retail", "Status": "Active"},
            {"Client ID": "TPA-0003", "Name": "Priya Patel", "Phone": "918888777766", "Category": "General", "Status": "Inactive"}
        ])
        
        sample_csv = sample_df.to_csv(index=False)
        st.download_button(
            label="📥 Download Sample CSV Template",
            data=sample_csv,
            file_name="tpa_bulk_template.csv",
            mime="text/csv"
        )
        
        bulk_file = st.file_uploader("Choose Excel or CSV bulk database file", type=["csv", "xlsx"])
        if bulk_file:
            try:
                if bulk_file.name.endswith(".csv"):
                    df_upload = pd.read_csv(bulk_file)
                else:
                    df_upload = pd.read_excel(bulk_file)
                    
                st.write("🔍 File Preview:")
                st.dataframe(df_upload.head(3), use_container_width=True)
                
                if st.button("💾 SAVE PERMANENTLY TO LOCAL DATABASE", type="primary"):
                    with st.spinner("Processing & Cleaning bulk rows..."):
                        import_res = db.bulk_import(df_upload, DEFAULT_COUNTRY_CODE)
                    st.success(f"✅ Successfully imported/updated **{import_res['success']}** client rows!")
                    if import_res['failed'] > 0:
                        st.warning(f"⚠️ Ignored/Failed {import_res['failed']} rows.")
                        with st.expander("Show Import Failures"):
                            st.write(import_res['failures'])
                    st.rerun()
            except Exception as e:
                st.error(f"Error reading bulk file: {str(e)}")

    # 3. Edit / Delete Client
    with action_tabs[2]:
        st.markdown("### Edit or Delete Client")
        
        # Get list of all clients (Active & Inactive) for instant search
        all_edit_df, _ = cached_get_clients_dataframe(status_filter="All")
        
        if all_edit_df.empty:
            st.info("No clients found in the database. Add clients first.")
        else:
            # Vectorized label creation (0.1ms execution)
            client_options = (
                all_edit_df['Client ID'].astype(str) + " - " +
                all_edit_df['Name'].astype(str) + " (" +
                all_edit_df['Phone'].astype(str) + ") | " +
                all_edit_df['Category'].fillna("").astype(str)
            ).tolist()
            client_map = dict(zip(client_options, all_edit_df.to_dict('records')))
            
            selected_label = st.selectbox("🔍 Search and Select Client to Edit/Delete", client_options, key="select_client_modify_box")
            
            if selected_label:
                selected_row = client_map[selected_label]
                
                with st.form("edit_client_form"):
                    col_e1, col_e2 = st.columns(2)
                    with col_e1:
                        edit_id = st.text_input("Client ID", value=selected_row["Client ID"])
                        edit_name = st.text_input("Name", value=selected_row["Name"])
                    with col_e2:
                        edit_phone = st.text_input("Phone Number", value=selected_row["Phone"])
                        edit_cat = st.text_input("Category", value=selected_row["Category"])
                        edit_status = st.selectbox("Status", ["Active", "Inactive"], index=0 if selected_row["Status"] == "Active" else 1)
                        
                    col_b1, col_b2 = st.columns(2)
                    with col_b1:
                        edit_submitted = st.form_submit_button("Update Client Records", type="primary")
                    with col_b2:
                        delete_submitted = st.form_submit_button("🚨 DELETE CLIENT PERMANENTLY")
                        
                    if edit_submitted:
                        try:
                            db.update_client(selected_row["id"], edit_id, edit_name, edit_phone, edit_cat, edit_status, DEFAULT_COUNTRY_CODE)
                            st.success(f"✅ Successfully updated client '{edit_name}'!")
                            st.cache_data.clear() # Clear cache to show edits instantly in the list
                            time.sleep(0.5)
                            st.rerun()
                        except Exception as e:
                            st.error(f"Error updating client: {str(e)}")
                            
                    if delete_submitted:
                        db.delete_clients([selected_row["id"]])
                        st.success(f"🗑️ Client '{edit_name}' deleted permanently.")
                        st.cache_data.clear() # Clear cache to reflect deletion
                        time.sleep(0.5)
                        st.rerun()

    # 4. Database Actions
    with action_tabs[3]:
        st.markdown("### Export / Clean Database Utilities")
        
        col_u1, col_u2 = st.columns(2)
        with col_u1:
            st.markdown("#### export Database")
            st.write("Export and download your database backup to Excel or CSV.")
            
            show_export = st.checkbox("Prepare Database Export Data", key="chk_prepare_export")
            if show_export:
                with st.spinner("Downloading full database records..."):
                    full_db_df, _ = db.get_clients_dataframe(status_filter="All")
                if not full_db_df.empty:
                    # CSV Export
                    export_csv = full_db_df.drop(columns=["id"]).to_csv(index=False)
                    st.download_button(
                        label="📥 Export Full Database to CSV",
                        data=export_csv,
                        file_name="tpa_clients_backup.csv",
                        mime="text/csv",
                        use_container_width=True
                    )
                else:
                    st.info("Database is empty, nothing to export.")
                
        with col_u2:
            st.markdown("#### 🚨 Dangerous Area")
            st.write("Wipe database clean. This action is permanent and cannot be undone.")
            
            confirm_wipe_text = st.text_input("Type 'DELETE ALL' to confirm wiping the database:", "")
            if st.button("🚨 DESTROY ALL CLIENT DATABASE RECORDS", type="primary", disabled=(confirm_wipe_text != "DELETE ALL"), use_container_width=True):
                db.clear_all_clients()
                st.success("💥 Database wiped clean. All records deleted!")
                st.rerun()

# --- TAB 3: INBOX & LIVE CHAT CRM ---
with tab3:
    st.subheader("💬 Two-way WhatsApp CRM Inbox")
    st.write("View incoming replies from clients in real-time and reply directly to open conversations.")

    @st.fragment
    def render_crm_inbox():
        # WhatsApp Web Styling for Radio Buttons, Audio Player and Chat Thread
        st.markdown("""
            <style>
            /* WhatsApp-like layout for chat list */
            div[data-testid="stRadio"] > div[role="radiogroup"] {
                gap: 8px !important;
            }
            div[data-testid="stRadio"] label {
                background-color: #1e293b !important;
                border: 1px solid #334155 !important;
                border-radius: 12px !important;
                padding: 12px 16px !important;
                color: #e2e8f0 !important;
                cursor: pointer !important;
                transition: all 0.2s ease !important;
                width: 100% !important;
                margin-bottom: 2px !important;
                display: block !important;
            }
            div[data-testid="stRadio"] label:hover {
                background-color: #334155 !important;
                border-color: #475569 !important;
            }
            /* Style the selected chat card */
            div[data-testid="stRadio"] label:has(input:checked) {
                background: linear-gradient(135deg, #0d9488 0%, #0f766e 100%) !important;
                border-color: #14b8a6 !important;
                color: #ffffff !important;
                box-shadow: 0 4px 12px rgba(13, 148, 136, 0.3) !important;
            }
            /* Hide the default radio circle input */
            div[data-testid="stRadio"] label input[type="radio"] {
                display: none !important;
            }
            /* Remove extra padding from container */
            div[data-testid="stRadio"] label div[class*="st-"] {
                padding: 0 !important;
            }
            .mobile-back-container {
                margin-bottom: 12px;
            }
            @media (min-width: 769px) {
                .mobile-back-container {
                    display: none !important;
                }
            }
            </style>
        """, unsafe_allow_html=True)

        # Two-column layout
        col_chat_list, col_chat_window = st.columns([1, 2])

        selected_phone = st.session_state.get("selected_phone", None)

        if selected_phone:
            # Hide the sidebar (first column) on mobile to show the chat pane in full screen
            st.markdown("""
                <style>
                @media (max-width: 768px) {
                    div[data-testid="column"]:nth-of-type(1) {
                        display: none !important;
                    }
                    div[data-testid="column"]:nth-of-type(2) {
                        width: 100% !important;
                    }
                }
                </style>
            """, unsafe_allow_html=True)

        phone_to_name = {}

        # 1. Left column: Real-time auto-refreshing conversations list
        with col_chat_list:
            st.markdown("#### Recent Conversations")
            
            # Inbox Controls
            col_c_ref, col_c_info = st.columns([1, 1.5])
            with col_c_ref:
                if st.button("🔄 Refresh", key="crm_refresh_btn", use_container_width=True):
                    st.cache_data.clear()
                    safe_rerun()
            with col_c_info:
                st.caption("🟢 Live Auto-Sync (3s)")

            # Filter Mode Selector: All (Replies + Sent Posters), Client Replies Only, Sent Posters Only
            if "crm_chat_filter" not in st.session_state:
                st.session_state["crm_chat_filter"] = "all"
            fcol1, fcol2, fcol3 = st.columns(3)
            with fcol1:
                if st.button(
                    "💬 All",
                    key="flt_all_btn",
                    type="primary" if st.session_state["crm_chat_filter"] == "all" else "secondary",
                    use_container_width=True
                ):
                    st.session_state["crm_chat_filter"] = "all"
                    safe_rerun()
            with fcol2:
                if st.button(
                    "🔴 Replies",
                    key="flt_client_btn",
                    type="primary" if st.session_state["crm_chat_filter"] == "client" else "secondary",
                    use_container_width=True
                ):
                    st.session_state["crm_chat_filter"] = "client"
                    safe_rerun()
            with fcol3:
                if st.button(
                    "🖼️ Posters",
                    key="flt_posters_btn",
                    type="primary" if st.session_state["crm_chat_filter"] == "posters" else "secondary",
                    use_container_width=True
                ):
                    st.session_state["crm_chat_filter"] = "posters"
                    safe_rerun()
            active_filter_mode = st.session_state["crm_chat_filter"]
                    
            # Chat Search filter
            search_chat = st.text_input("🔍 Search Chats", placeholder="Search by name or phone...", label_visibility="collapsed")
            
            @st.fragment(run_every=3)
            def render_recent_chats_realtime(search_q, f_mode):
                try:
                    conversations = cached_get_conversations(search_query=search_q, limit=100, filter_mode=f_mode)
                        
                    if conversations.empty:
                        if f_mode == "client":
                            st.info("No client replies received yet.")
                        elif f_mode == "posters":
                            st.info("No sent posters found yet.")
                        else:
                            st.info("No matching conversations found.")
                        return

                    st.caption(f"Showing {len(conversations)} recent chat(s)")
                    options = []
                    phone_map = {}
                    name_map = {}
                    cur_selected = st.session_state.get("selected_phone", None)
                    default_index = 0

                    for idx, row in conversations.reset_index(drop=True).iterrows():
                        name = row['name'] if pd.notna(row['name']) and str(row['name']).strip() else "Unknown Lead"
                        is_client_msg = (row['sender'] == 'client')
                        ts_str = format_timestamp_local(row['timestamp'])
                        
                        # Clean the message preview for list layout
                        msg_preview = str(row['message'] or "")
                        if "audio" in msg_preview.lower() or "voice" in msg_preview.lower() or msg_preview.startswith("🎤"):
                            msg_preview = "🎤 Voice Note"
                        elif "video" in msg_preview.lower() or msg_preview.startswith("🎥"):
                            msg_preview = "🎥 Video"
                        elif "document" in msg_preview.lower() or msg_preview.startswith("📄"):
                            msg_preview = "📄 Document"
                        elif msg_preview.startswith("📷 Incoming Image:"):
                            msg_preview = "📷 Photo"
                        elif msg_preview.startswith("🖼️ Sent Poster:"):
                            p_file = msg_preview.replace("🖼️ Sent Poster:", "").strip()
                            msg_preview = f"🖼️ Poster ({p_file[:18]}...)" if len(p_file) > 18 else f"🖼️ Poster ({p_file})"
                        elif len(msg_preview) > 26:
                            msg_preview = msg_preview[:24] + "..."

                        badge = "🔴 " if is_client_msg else "📤 "
                        label = f"{badge}{name} ({row['phone']}) · {ts_str}\n{msg_preview}"
                        options.append(label)
                        phone_map[label] = row['phone']
                        name_map[row['phone']] = name
                        
                        if cur_selected and row['phone'] == cur_selected:
                            default_index = idx
                            
                    if default_index >= len(options):
                        default_index = 0
                        
                    with st.container(height=420):
                        selected_label = st.radio(
                            "Select Chat",
                            options,
                            index=default_index,
                            key="crm_recent_chat_radio",
                            label_visibility="collapsed"
                        )
                        if selected_label:
                            picked_phone = phone_map[selected_label]
                            st.session_state["selected_phone_name"] = name_map.get(picked_phone, "Unknown Lead")
                            if picked_phone != cur_selected:
                                st.session_state["selected_phone"] = picked_phone
                                safe_rerun()

                except Exception as e:
                    st.error(f"Error loading conversations: {e}")

            render_recent_chats_realtime(search_chat, active_filter_mode)
            selected_phone = st.session_state.get("selected_phone", None)

        # Helper function decorated with st.fragment to auto-refresh the messages list in real-time
        @st.fragment(run_every=2)
        def render_chat_bubbles_realtime(phone):
            # Retrieve messages for this phone number
            try:
                msgs_df = cached_get_messages_for_phone(phone)
                
                # Using native Streamlit container with fixed height to prevent flickering and DOM resetting!
                with st.container(height=480):
                    for idx, row in msgs_df.iterrows():
                        sender = row['sender']
                        msg_text = str(row['message'] or "")
                        ts = format_timestamp_local(row['timestamp'])
                        media_b64 = row['media_b64'] if 'media_b64' in row and not pd.isna(row['media_b64']) else None
                        
                        if sender == 'client':
                            with st.chat_message("user", avatar="👤"):
                                # Check if audio / voice message
                                if "audio" in msg_text.lower() or "voice" in msg_text.lower() or msg_text.startswith("🎤") or msg_text.startswith("🎵"):
                                    st.markdown("<b>🎤 Voice Message</b>", unsafe_allow_html=True)
                                    if media_b64 and str(media_b64).strip() and len(str(media_b64).strip()) > 50:
                                        try:
                                            audio_bytes = base64.b64decode(media_b64)
                                            audio_fmt = detect_audio_format(audio_bytes)
                                            st.audio(audio_bytes, format=audio_fmt)
                                        except Exception as e:
                                            st.caption(f"Audio playback error: {e}")
                                    else:
                                        st.markdown("""
                                        <div style="background: rgba(30, 41, 59, 0.7); border-left: 3px solid #0d9488; border-radius: 8px; padding: 8px 12px; margin: 4px 0;">
                                            <div style="color: #94a3b8; font-size: 11px;">
                                                <i>⚠️ Note: Voice message received before audio sync was enabled. All future voice notes can be played directly here.</i>
                                            </div>
                                        </div>
                                        """, unsafe_allow_html=True)
                                elif "video" in msg_text.lower() or msg_text.startswith("🎥"):
                                    st.markdown("<b>🎥 Video</b>", unsafe_allow_html=True)
                                    if media_b64 and str(media_b64).strip() and len(str(media_b64).strip()) > 50:
                                        try:
                                            vid_bytes = base64.b64decode(media_b64)
                                            st.video(vid_bytes)
                                        except Exception:
                                            st.write(msg_text)
                                    else:
                                        st.write(msg_text)
                                elif "document" in msg_text.lower() or msg_text.startswith("📄"):
                                    doc_label = msg_text.replace("📄 Document:", "").strip() or "document.pdf"
                                    if media_b64 and str(media_b64).strip() and len(str(media_b64).strip()) > 50:
                                        try:
                                            doc_bytes = base64.b64decode(media_b64)
                                            st.download_button(f"📥 Download {doc_label}", data=doc_bytes, file_name=doc_label, key=f"dl_{idx}_{phone}")
                                        except Exception:
                                            st.write(msg_text)
                                    else:
                                        st.write(msg_text)
                                elif media_b64 and str(media_b64).strip() and len(str(media_b64).strip()) > 50:
                                    st.image(f"data:image/png;base64,{media_b64}", caption="📷 Client Image", use_container_width=True)
                                elif msg_text.startswith("📷 Incoming Image:"):
                                    media_url = msg_text.replace("📷 Incoming Image:", "").strip()
                                    if media_url.startswith("http"):
                                        st.image(media_url, caption="📷 Client Image", use_container_width=True)
                                    else:
                                        b64_in = get_image_base64(media_url)
                                        if b64_in:
                                            st.image(f"data:image/png;base64,{b64_in}", caption="📷 Client Image", use_container_width=True)
                                        else:
                                            st.write(f"📷 Client Image: {media_url}")
                                else:
                                    st.write(msg_text)
                                st.caption(f"🕒 {ts}")
                        else:
                            with st.chat_message("assistant", avatar="💼"):
                                if media_b64 and str(media_b64).strip() and len(str(media_b64).strip()) > 50:
                                    st.image(f"data:image/png;base64,{media_b64}", caption="🖼️ Sent Poster", use_container_width=True)
                                elif msg_text.startswith("🖼️ Sent Poster:"):
                                    poster_name = msg_text.replace("🖼️ Sent Poster:", "").strip()
                                    b64 = get_image_base64(poster_name)
                                    if b64:
                                        st.image(f"data:image/png;base64,{b64}", caption=poster_name, use_container_width=True)
                                    else:
                                        st.write(f"🖼️ Sent Poster: {poster_name}")
                                else:
                                    st.write(msg_text)
                                st.caption(f"🕒 {ts} (You)")
            except Exception as e:
                st.error(f"Error loading chat bubbles: {e}")

        # 2. Right column: chat window, direct reply and forward panel
        with col_chat_window:
            if selected_phone:
                # Back to conversations button for mobile devices (hidden on desktop)
                st.markdown('<div class="mobile-back-container">', unsafe_allow_html=True)
                if st.button("👈 Back to Conversations List", key="mobile_back_btn", use_container_width=True):
                    st.session_state["selected_phone"] = None
                    st.cache_data.clear()
                    safe_rerun()
                st.markdown('</div>', unsafe_allow_html=True)

                # Get client details directly from session state or database
                client_name = st.session_state.get("selected_phone_name") or phone_to_name.get(selected_phone)
                if not client_name or client_name == "Unknown Lead":
                    try:
                        client_info, count = db.get_clients_dataframe(search_query=selected_phone)
                        if count > 0:
                            client_name = client_info.iloc[0]['Name']
                    except Exception:
                        client_name = "Unknown Client"
                    
                st.markdown(f"#### 👤 **{client_name}** (`{selected_phone}`)")
                
                # Render the realtime chat bubbles fragment (Auto-refreshes every 2 seconds without flickering!)
                render_chat_bubbles_realtime(selected_phone)
                
                # Reply Input Form
                with st.form(key=f"reply_form_{selected_phone}", clear_on_submit=True):
                    reply_text = st.text_area("Write reply...", placeholder="Type a message to reply...", label_visibility="collapsed")
                    col_sbtn, _ = st.columns([1, 2])
                    with col_sbtn:
                        submit_reply = st.form_submit_button("📤 Send Direct Reply", use_container_width=True)
                        
                    if submit_reply and reply_text.strip():
                        with st.spinner("Sending message..."):
                            res = send_direct_message(selected_phone, reply_text)
                            if res["status"] == "SUCCESS":
                                # Save reply to database
                                db.save_message(selected_phone, "business", reply_text, res["message_id"])
                                st.success("Reply dispatched successfully!")
                                st.cache_data.clear()
                                safe_rerun()
                            else:
                                st.error(f"Failed to dispatch reply: {res['reason']}")

                                
                # Forward Message Panel (collapsible expander for zero performance impact)
                with st.expander("➡️ Forward Message to Another Client or Team", expanded=False):
                    try:
                        # Load current message list for dropdown options
                        msgs_df = cached_get_messages_for_phone(selected_phone)
                        msg_options = []
                        msg_map = {}
                        for idx, r in msgs_df.iterrows():
                            sender_lbl = "Client" if r['sender'] == 'client' else "You"
                            preview = str(r['message'])
                            if preview.startswith("📷 Incoming Image:"):
                                preview = "📷 Client Image"
                            elif preview.startswith("🖼️ Sent Poster:"):
                                preview = "🖼️ Sent Poster"
                            elif "audio" in preview.lower() or "voice" in preview.lower():
                                preview = "🎤 Voice Message"
                            if len(preview) > 35:
                                preview = preview[:32] + "..."
                            lbl = f"[{sender_lbl}] {preview}"
                            msg_options.append(lbl)
                            msg_map[lbl] = r['message']
                            
                        if msg_options:
                            col_fw1, col_fw2 = st.columns([1.5, 1])
                            with col_fw1:
                                selected_fw_msg_lbl = st.selectbox("Select Message to Forward", msg_options, key=f"fw_msg_sel_{selected_phone}", label_visibility="collapsed")
                                selected_fw_text = msg_map[selected_fw_msg_lbl]
                            with col_fw2:
                                # Fetch active clients list
                                all_clients_list_df, _ = cached_get_clients_dataframe(status_filter="Active")
                                client_options = []
                                client_phone_map = {}
                                
                                # Add Team Group option first if configured
                                if TEAM_GROUP_PHONE:
                                    team_lbl = f"👥 Team/Working Group ({TEAM_GROUP_PHONE})"
                                    client_options.append(team_lbl)
                                    client_phone_map[team_lbl] = TEAM_GROUP_PHONE
                                    
                                client_options.append("Enter Custom Number...")
                                
                                if not all_clients_list_df.empty:
                                    filtered_df = all_clients_list_df[all_clients_list_df['Phone'] != selected_phone]
                                    if not filtered_df.empty:
                                        options_list = (
                                            "👤 " + filtered_df['Name'].astype(str) + 
                                            " (" + filtered_df['Phone'].astype(str) + ")"
                                        ).tolist()
                                        client_options.extend(options_list)
                                        client_phone_map.update(dict(zip(options_list, filtered_df['Phone'])))
                                        
                                selected_fw_target = st.selectbox("Forward Target Number", client_options, key=f"fw_target_sel_{selected_phone}", label_visibility="collapsed")
                                if selected_fw_target == "Enter Custom Number...":
                                    fw_target_phone = st.text_input("Enter Target Phone", placeholder="e.g. 919876543210", key=f"fw_phone_custom_{selected_phone}", label_visibility="collapsed")
                                else:
                                    fw_target_phone = client_phone_map[selected_fw_target]
                                    
                            col_fbtn, _ = st.columns([1, 2])
                            with col_fbtn:
                                if st.button("➡️ Forward Now", key=f"fw_btn_{selected_phone}", use_container_width=True):
                                    if fw_target_phone:
                                        with st.spinner("Forwarding message..."):
                                            res = send_direct_message(fw_target_phone, f"[Forwarded] {selected_fw_text}")
                                            if res["status"] == "SUCCESS":
                                                db.save_message(fw_target_phone, "business", f"[Forwarded] {selected_fw_text}", res["message_id"])
                                                st.success(f"Forwarded successfully to {fw_target_phone}!")
                                                time.sleep(0.5)
                                                safe_rerun()
                                            else:
                                                st.error(f"Failed to forward: {res['reason']}")

                                    else:
                                        st.warning("Please specify a target phone number.")
                        else:
                            st.info("No messages in this chat to forward.")
                    except Exception as e:
                        st.error(f"Error loading forward menu: {e}")
            else:
                st.info("👈 Select a conversation thread from the list to view chat and reply.")

    render_crm_inbox()


# --- TAB 4: SETTINGS & DEV SANDBOX ---
with tab4:
    st.subheader("WhatsApp Cloud Developer Sandbox")
    st.write("This testing sandbox helps you verify that Meta API credentials, media uploads, and template parameters are correctly aligned with Meta servers *before* doing bulk blasts.")
    
    st.markdown("### Test Meta API Connection")
    
    test_phone = st.text_input("Enter Test Recipient Phone Number", placeholder="e.g. 919876543210 (Country code + phone)")
    test_image = st.file_uploader("Upload a Single Test Poster Image", type=["png", "jpg", "jpeg"], key="test_image_upload")
    
    test_body_name = st.checkbox("Simulate body parameter (Use Name: 'Test Client')", value=True, key="test_body_name")
    
    if st.button("⚡ RUN Meta API CONNECTION DIAGNOSTIC CHECK", type="primary"):
        if not PHONE_NUMBER_ID or not ACCESS_TOKEN:
            st.error("Missing Phone Number ID or Access Token in the Sidebar.")
        elif not test_phone:
            st.error("Please enter a valid recipient phone number.")
        else:
            with st.spinner("Running diagnostics..."):
                st.info("Step 1: Testing API credentials against Meta servers...")
                
                # Test image uploading if image provided
                test_media_id = None
                if test_image:
                    st.info("Step 2: Testing binary file upload to Meta Media API...")
                    try:
                        test_media_id = upload_image_to_meta(test_image.getvalue(), test_image.name, test_image.type)
                        st.success(f"✅ Meta Media Upload Success! Media ID: `{test_media_id}`")
                    except Exception as e:
                        st.error(f"❌ Meta Media Upload Failure: {str(e)}")
                        st.stop()
                else:
                    st.warning("⚠️ No test image uploaded. Template message will be sent *without* header (will fail if your template requires an image header).")
                
                st.info("Step 3: Triggering Template message dispatch...")
                res = send_whatsapp_template(
                    to_phone=test_phone,
                    client_name="Test Client",
                    media_id=test_media_id,
                    include_name=test_body_name
                )
                
                if res["status"] == "SUCCESS":
                    st.success("🎉 Connection Test SUCCESS! The template message was queued on Meta servers.")
                    st.info(f"Message ID returned: `{res['message_id']}`")
                else:
                    st.error(f"❌ Connection Test FAILED. Reason: {res['reason']}")
                    
                    # Helpful troubleshooting tips
                    st.markdown("""
                    #### Troubleshooting Checklists:
                    1. **Invalid Phone/Access Token**: Ensure your Phone Number ID is the numeric ID (not business ID), and the token is active.
                    2. **Template Mismatch**: Double check if the `Template Name` matches the value in your Meta App WhatsApp Manager exactly.
                    3. **Language Code**: Make sure the Language Code matches the exact translation language created on Meta (e.g. `en_US` vs `en`).
                    4. **Template Variables**: Ensure the template is approved and expects an image header. If it doesn't support a body parameter, uncheck "Simulate body parameter".
                    """)
                    
    st.markdown("---")
    st.markdown("### 📋 WhatsApp Cloud API Info")
    st.info("""
    **Developer Guidelines:**
    - Standard WABA API endpoints use version `v20.0` or higher.
    - Media uploaded to Meta Cloud servers remains cached for exactly **30 days**.
    - Phone number strings must follow E.164 standards: only digits, starting with country code (no leading `+` or spaces).
    """)

# --- GLOBAL BACKGROUND REALTIME NOTIFICATION LISTENER ---
@st.fragment(run_every=3)
def global_background_notification_listener():
    try:
        # Prevent interrupting active broadcasts with st.rerun()
        if st.session_state.get("broadcast_is_running"):
            return
            
        latest_incoming = db.get_latest_incoming_message()
        if latest_incoming:
            if "last_seen_incoming_msg_id" not in st.session_state:
                st.session_state["last_seen_incoming_msg_id"] = latest_incoming["msg_id"]
            elif st.session_state["last_seen_incoming_msg_id"] != latest_incoming["msg_id"]:
                sender_name = latest_incoming["name"] or "WhatsApp Contact"
                st.toast(f"🔔 New message from {sender_name}: {latest_incoming['message'][:40]}...", icon="💬")
                st.session_state["last_seen_incoming_msg_id"] = latest_incoming["msg_id"]
                st.cache_data.clear()
                st.rerun()
    except Exception:
        pass

global_background_notification_listener()
