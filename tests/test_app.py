import pytest
import os
import json
from unittest.mock import patch, MagicMock
from app import app

@pytest.fixture
def client():
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client

@patch('app.requests.put')
@patch('app.client')
def test_submit_form(mock_client, mock_put, client):
    # Setup mocks
    mock_client.upload_file.return_value = {"name": "tone.wav"}
    mock_client.queue_prompt.return_value = "prompt_id_123"
    
    mock_put.return_value.status_code = 200

    # Mock file upload
    from io import BytesIO
    data = {
        'text': 'Test Text',
        'Happy': 'on',
        'Surprise': 'on',
        'file': (BytesIO(b'fake audio content'), 'test.mp3')
    }

    # Mock pydub (AudioSegment) to avoid ffmpeg dependency during test if not present
    with patch('app.AudioSegment') as mock_audio:
        mock_audio.from_file.return_value.export.return_value = None # Mock export

        # We need to ensure the workflow file exists or mock open
        # Since we are running in an environment where the file should exist, we can let it read real file
        # Or mock it to be safe and fast.
        
        # We also need to ensure the workflow file exists or mock open
        # Since we are running in an environment where the file should exist, we can let it read real file.
        
        # We need to make sure the upload folder is clean or exists.
        if not os.path.exists('uploads'):
            os.makedirs('uploads')
            
        # Create a dummy tone.wav because the mocked export won't create it
        with open('uploads/tone.wav', 'wb') as f:
            f.write(b'dummy wav content')
        
        response = client.post('/submit', data=data, content_type='multipart/form-data')
        
        if response.status_code != 200:
            print(f"Error Response: {response.data}")
            
        assert response.status_code == 200
        assert b"success" in response.data or b"prompt_id" in response.data

        # Verify OBS upload
        mock_put.assert_called()
        args, kwargs = mock_put.call_args
        assert args[0] == "http://obs.dimond.top/tone.wav"
        
        # Verify ComfyUI upload
        mock_client.upload_file.assert_called()
        
        # Verify Queue Prompt
        mock_client.queue_prompt.assert_called()

def test_workflow_logic():
    # Test the logic of modifying the JSON
    from app import modify_workflow
    
    # Create a dummy workflow
    workflow = {
        "27": {"inputs": {"text": "default"}},
        "47": {"inputs": {"Happy": 0, "Sad": 0, "Neutral": 0}},
        "29": {"inputs": {"audio": "default.wav"}}
    }
    
    text = "New Text"
    emotions = ["Happy", "Sad"] # Checkboxes checked
    filename = "tone.wav"
    
    modified = modify_workflow(workflow, text, emotions, filename)
    
    assert modified["27"]["inputs"]["text"] == "New Text"
    assert modified["47"]["inputs"]["Happy"] == 0.75
    assert modified["47"]["inputs"]["Sad"] == 0.75
    assert modified["47"]["inputs"]["Neutral"] == 0
    assert modified["29"]["inputs"]["audio"] == "tone.wav"
