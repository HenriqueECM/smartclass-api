import os
import json
import base64
import vertexai
from dotenv import load_dotenv
 
load_dotenv()
 
def init_vertex():
    raw_key = os.getenv("GCP_SA_KEY")
    project_id = os.getenv("GCP_PROJECT_NAME")
    location = os.getenv("GCP_LOCATION")
   
    if not raw_key:
        print("Warning: GCP_SA_KEY not found.")
        return
 
    file_path = os.path.join(os.getcwd(), "gcp-credentials.json")
 
    try:
        try:
            decoded_content = base64.b64decode(raw_key).decode('utf-8')
            json_data = json.loads(decoded_content)
        except Exception:
            json_data = json.loads(raw_key)
 
        with open(file_path, "w") as f:
            json.dump(json_data, f)
 
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = file_path
 
        vertexai.init(project=project_id, location=location)
       
    except Exception as e:
        print(f"Error generating credentials file: {e}")