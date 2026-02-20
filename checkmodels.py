from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()
client = OpenAI()

models = client.models.list()
for model in sorted(models, key=lambda x: x.id):
    print(model.id)