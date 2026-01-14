import os
import json
import requests
from flask import Flask, render_template, request, jsonify
from werkzeug.utils import secure_filename
try:
    from pydub import AudioSegment
except ImportError:
    AudioSegment = None

from comfy_utils import ComfyUIClient

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ComfyUI Client
client = ComfyUIClient()

OBS_URL = "http://obs.dimond.top/tone.wav"

def modify_workflow(workflow, text, emotions, filename):
    """
    Modifies the workflow JSON based on inputs.
    """
    # 1. Update Text (Node 27)
    if "27" in workflow and "inputs" in workflow["27"]:
        workflow["27"]["inputs"]["text"] = text

    # 2. Update Emotions (Node 47)
    # Emotions list: Happy, Angry, Sad, Fear, Hate, Low, Surprise, Neutral
    all_emotions = ["Happy", "Angry", "Sad", "Fear", "Hate", "Low", "Surprise", "Neutral"]
    if "47" in workflow and "inputs" in workflow["47"]:
        for emo in all_emotions:
            if emo in emotions:
                workflow["47"]["inputs"][emo] = 0.75
            else:
                workflow["47"]["inputs"][emo] = 0  # Reset others or keep default? 
                # Requirement says "checkbox... assign 0.75". implied others are 0 or default.
                # The reminder showed "Sad": 0. So likely 0 is default.

    # 3. Update Audio File (Node 29)
    if "29" in workflow and "inputs" in workflow["29"]:
        workflow["29"]["inputs"]["audio"] = filename
        
    return workflow

@app.route('/', methods=['GET'])
def index():
    return render_template('index.html')

@app.route('/submit', methods=['POST'])
def submit():
    try:
        text = request.form.get('text')
        # Get list of checked emotions
        # In HTML form, checkboxes with same name return a list, 
        # but if they have different names (e.g. name="Happy"), we need to check each.
        # User said "several multi-select checkboxes".
        # I'll implement them as <input type="checkbox" name="emotions" value="Happy">
        emotions = request.form.getlist('emotions')
        
        file = request.files.get('file')
        
        if not text or not file:
            return jsonify({"error": "Missing text or file"}), 400

        # Save and Convert File
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        # Convert to wav and rename to tone.wav
        tone_path = os.path.join(app.config['UPLOAD_FOLDER'], 'tone.wav')
        
        if AudioSegment:
            try:
                audio = AudioSegment.from_file(filepath)
                audio.export(tone_path, format="wav")
            except Exception as e:
                # Fallback if ffmpeg missing or other error: just rename if possible
                print(f"Audio conversion failed: {e}")
                # If conversion fails, we might just copy it if it's already compatible, 
                # but to be safe let's just try to rename/copy
                import shutil
                shutil.copy(filepath, tone_path)
        else:
            # Fallback
            import shutil
            shutil.copy(filepath, tone_path)

        # Upload to OBS
        # Command: curl --upload-file file.txt http://obs.dimond.top/file.txt
        # Using PUT
        try:
            with open(tone_path, 'rb') as f:
                requests.put(OBS_URL, data=f)
        except Exception as e:
            return jsonify({"error": f"Failed to upload to OBS: {e}"}), 500

        # Upload to ComfyUI
        # We also need to upload the file to ComfyUI so Node 29 can find it.
        # Node 29 expects "tone.wav" in the input directory.
        try:
            client.upload_file(tone_path, overwrite=True)
        except Exception as e:
            return jsonify({"error": f"Failed to upload to ComfyUI: {e}"}), 500

        # Load and Modify Workflow
        workflow_path = os.path.join('comfyapi', 'indextts2-basic_emo.json')
        if not os.path.exists(workflow_path):
             return jsonify({"error": "Workflow file not found"}), 500
             
        with open(workflow_path, 'r', encoding='utf-8') as f:
            workflow = json.load(f)
            
        workflow = modify_workflow(workflow, text, emotions, "tone.wav")
        
        # Queue Prompt
        prompt_id = client.queue_prompt(workflow)
        
        if prompt_id:
            return jsonify({"status": "success", "prompt_id": prompt_id})
        else:
            return jsonify({"error": "Failed to queue prompt"}), 500

    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)
