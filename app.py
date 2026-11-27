import os
import uuid
from io import BytesIO
from pathlib import PurePosixPath
from datetime import datetime, timedelta, timezone

from flask import Flask
from flask import render_template
from flask import request
from flask import redirect
from flask import url_for
from flask import send_file

from azure.data.tables import TableServiceClient
from azure.storage.blob import BlobServiceClient, ContentSettings

app = Flask(__name__)

# 接続文字列
CONNECTION_STRING = os.environ["AZURE_STORAGE_CONNECTION_STRING"]

# Table Storage
TABLE_NAME = "costpaposts"

service = TableServiceClient.from_connection_string(
    CONNECTION_STRING
)

table = service.create_table_if_not_exists(
    table_name=TABLE_NAME
)

# Blob Storage
blob_service = BlobServiceClient.from_connection_string(
    CONNECTION_STRING
)

CONTAINER_NAME = "images"

container_client = blob_service.get_container_client(
    CONTAINER_NAME
)

# コンテナーがなければ作成
if not container_client.exists():
    container_client.create_container()

# 日本時間
JST = timezone(timedelta(hours=9))


@app.route("/")
def index():

    posts = list(table.list_entities())

    posts.sort(
        key=lambda p: p.get("posted_at", ""),
        reverse=True
    )

    # 古い投稿のBlob URLと、新しい投稿のアプリ経由URLを両方扱う
    for post in posts:
        image_url = post.get("image_url", "")
        if image_url:
            if image_url.startswith("/images/"):
                continue
            blob_name = PurePosixPath(image_url.split("?", 1)[0]).name
            if blob_name:
                post["image_url"] = f"/images/{blob_name}"

    return render_template(
        "index.html",
        posts=posts
    )


@app.route("/images/<filename>")
def serve_image(filename):
    blob_client = container_client.get_blob_client(filename)
    properties = blob_client.get_blob_properties()
    downloaded = blob_client.download_blob().readall()

    content_type = properties.content_settings.content_type
    return send_file(
        BytesIO(downloaded),
        mimetype=content_type or "application/octet-stream",
        download_name=filename
    )


@app.route("/post", methods=["POST"])
def post():

    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    budget = request.form.get("budget", "").strip()
    area = request.form.get("area", "").strip()
    category = request.form.get("category", "").strip()

    image = request.files.get("image")

    image_url = ""

    if image and image.filename:

        original_name = PurePosixPath(image.filename.replace("\\", "/")).name
        filename = f"{uuid.uuid4()}_{original_name}"

        blob_client = container_client.get_blob_client(
            filename
        )

        blob_client.upload_blob(
            image,
            overwrite=True,
            content_settings=ContentSettings(
                content_type=image.mimetype or "application/octet-stream"
            )
        )

        image_url = f"/images/{filename}"

    if title and content:

        entity = {
            "PartitionKey": "board",
            "RowKey": str(uuid.uuid4()),

            "title": title,
            "content": content,
            "budget": budget,
            "area": area,
            "category": category,

            "image_url": image_url,

            "posted_at": datetime.now(JST).strftime(
                "%Y/%m/%d %H:%M:%S"
            )
        }

        table.create_entity(entity)

    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)