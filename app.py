import os
import json
import re
import uuid
from flask import Flask, render_template, request, jsonify
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# Debug: check if API key is loaded
api_key = os.environ.get("OPENROUTER_API_KEY")
print(f"API Key loaded: {api_key[:10]}..." if api_key else "API Key NOT FOUND")

# Initialize OpenRouter client
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=api_key
)

MODEL = "anthropic/claude-4.5-opus"

MEMBERS_FILE = "members.json"
PROMPTS_DIR = "prompts"

# Store conversation histories in memory
conversations = {}

def load_members():
    if os.path.exists(MEMBERS_FILE):
        with open(MEMBERS_FILE, "r") as f:
            data = json.load(f)
            if isinstance(data, dict) and "members" in data:
                return data["members"]
            return data
    return []

def save_members(members):
    with open(MEMBERS_FILE, "w") as f:
        json.dump({"members": members}, f, indent=2)
        
def load_prompt(name):
    prompt_path = os.path.join(PROMPTS_DIR, f"{name}.txt")
    if os.path.exists(prompt_path):
        with open(prompt_path, "r") as f:
            return f.read()
    return ""

def extract_profile(text):
    """Extract JSON profile from <SAVE_PROFILE> tags."""
    match = re.search(r'<SAVE_PROFILE>\s*(\{.*?\})\s*</SAVE_PROFILE>', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            return None
    return None
    
def extract_visualization(text):
    """Extract JSON visualization from <VISUALIZATION> tags."""
    match = re.search(r'<VISUALIZATION>\s*(\{.*?\})\s*</VISUALIZATION>', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError as e:
            print(f"JSON decode error: {e}")
            return None
    return None
    
def save_or_update_profile(profile):
    """Save a new profile or update existing one based on email or name."""
    members = load_members()
    
    profile_email = profile.get("email", "").lower().strip()
    profile_name = profile.get("name", "").lower().strip()
    
    existing_index = None
    for i, member in enumerate(members):
        member_email = member.get("email", "").lower().strip()
        member_name = member.get("name", "").lower().strip()
        
        if profile_email and member_email == profile_email:
            existing_index = i
            break
        if profile_name and member_name == profile_name:
            existing_index = i
            break
    
    if existing_index is not None:
        existing = members[existing_index]
        existing.update(profile)
        from datetime import date
        existing["last_updated"] = date.today().isoformat()
        members[existing_index] = existing
    else:
        from datetime import date
        profile["last_updated"] = date.today().isoformat()
        members.append(profile)
    
    save_members(members)
    return existing_index is not None
    
def get_session_id():
    """Get or create a session ID."""
    session_id = request.cookies.get('session_id')
    if not session_id:
        session_id = str(uuid.uuid4())
    return session_id

# Routes
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/onboarding")
def onboarding():
    return render_template("onboarding.html")

@app.route("/discovery")
def discovery():
    return render_template("discovery.html")

@app.route("/explore")
def explore():
    return render_template("explore.html")

@app.route('/rolodex')
def rolodex():
    return render_template('rolodex.html')


# API endpoints
@app.route('/api/people')
def get_people():
    members = load_members()
    return jsonify({"people": members})
    
@app.route("/api/onboarding", methods=["POST"])
def api_onboarding():
    session_id = get_session_id()
    user_message = request.json.get("message", "")
    
    if session_id not in conversations:
        conversations[session_id] = {"onboarding": [], "discovery": []}
    
    system_prompt = load_prompt("onboarding")
    members = load_members()
    
    if members:
        members_context = "\n\n## Existing Members Directory:\n\n"
        members_context += json.dumps(members, indent=2)
        system_prompt += members_context
    
    conversations[session_id]["onboarding"].append({
        "role": "user",
        "content": user_message
    })
    
    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=8096,
            messages=[
                {"role": "system", "content": system_prompt},
                *conversations[session_id]["onboarding"]
            ]
        )
        assistant_message = response.choices[0].message.content
    except Exception as e:
        print(f"API Error: {e}")
        return jsonify({"error": str(e)}), 500
    
    profile_saved = False
    was_update = False
    profile = extract_profile(assistant_message)
    if profile:
        was_update = save_or_update_profile(profile)
        profile_saved = True
        assistant_message = re.sub(
            r'<SAVE_PROFILE>\s*\{.*?\}\s*</SAVE_PROFILE>',
            '',
            assistant_message,
            flags=re.DOTALL
        ).strip()
    
    conversations[session_id]["onboarding"].append({
        "role": "assistant",
        "content": assistant_message
    })
    
    response_data = {
        "response": assistant_message,
        "profile_saved": profile_saved
    }
    
    if profile_saved:
        response_data["was_update"] = was_update
    
    resp = jsonify(response_data)
    resp.set_cookie('session_id', session_id)
    return resp

@app.route("/api/discovery", methods=["POST"])
def api_discovery():
    session_id = get_session_id()
    user_message = request.json.get("message", "")
    
    if session_id not in conversations:
        conversations[session_id] = {"onboarding": [], "discovery": []}
    
    system_prompt = load_prompt("discovery")
    members = load_members()
    
    if members:
        members_context = "\n\n## Current Members Directory:\n\n"
        members_context += json.dumps(members, indent=2)
        system_prompt += members_context
    else:
        system_prompt += "\n\n## Current Members Directory:\n\nNo members have been added yet."
    
    conversations[session_id]["discovery"].append({
        "role": "user",
        "content": user_message
    })
    
    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=8096,
            messages=[
                {"role": "system", "content": system_prompt},
                *conversations[session_id]["discovery"]
            ]
        )
        assistant_message = response.choices[0].message.content
    except Exception as e:
        print(f"API Error: {e}")
        return jsonify({"error": str(e)}), 500
    
    conversations[session_id]["discovery"].append({
        "role": "assistant",
        "content": assistant_message
    })
    
    resp = jsonify({"response": assistant_message})
    resp.set_cookie('session_id', session_id)
    return resp

@app.route("/api/visualize", methods=["POST"])
def api_visualize():
    """Generate a custom visualization based on user query."""
    query = request.json.get("query", "")
    
    if not query:
        return jsonify({"error": "No query provided"}), 400
    
    members = load_members()
    
    if len(members) < 2:
        return jsonify({
            "title": "Not enough members",
            "description": "Add more members to visualize connections.",
            "nodes": [],
            "edges": []
        })
    
    system_prompt = load_prompt("visualize")
    system_prompt += "\n\n" + json.dumps(members, indent=2)
    
    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=8096,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": query}
            ]
        )
        
        result = response.choices[0].message.content
        visualization = extract_visualization(result)
        
        if visualization:
            return jsonify(visualization)
        else:
            print(f"Failed to extract visualization from: {result}")
            return jsonify({
                "error": "Failed to generate visualization",
                "raw": result
            }), 500
    
    except Exception as e:
        print(f"Error generating visualization: {e}")
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(debug=True)