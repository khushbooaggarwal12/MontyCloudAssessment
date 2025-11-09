import os
import boto3
import uuid
from flask import Flask, request, jsonify, send_from_directory
from botocore.exceptions import NoCredentialsError
import mimetypes

app = Flask(__name__)

os.environ['AWS_ACCESS_KEY_ID'] = 'test'
os.environ['AWS_SECRET_ACCESS_KEY'] = 'test'
os.environ['AWS_DEFAULT_REGION'] = 'us-east-1'

# LocalStack AWS configuration
S3_BUCKET = 'images-bucket'
DYNAMODB_TABLE = 'image_metadata'
REGION = 'us-east-1'

s3_client = boto3.client('s3', region_name=REGION, endpoint_url="http://localhost:4566")
dynamodb_client = boto3.client('dynamodb', region_name=REGION, endpoint_url="http://localhost:4566")
dynamodb_resource = boto3.resource('dynamodb', region_name=REGION, endpoint_url="http://localhost:4566")

# Create S3 bucket and DynamoDB table if they don't exist
def init_localstack():
    try:
        s3_client.head_bucket(Bucket=S3_BUCKET)
    except:
        s3_client.create_bucket(Bucket=S3_BUCKET)

    try:
        dynamodb_resource.Table(DYNAMODB_TABLE).load()
    except:
        table = dynamodb_client.create_table(
            TableName=DYNAMODB_TABLE,
            KeySchema=[{'AttributeName': 'image_id', 'KeyType': 'HASH'}],
            AttributeDefinitions=[{'AttributeName': 'image_id', 'AttributeType': 'S'}],
            ProvisionedThroughput={'ReadCapacityUnits': 5, 'WriteCapacityUnits': 5}
        )
        table.meta.client.get_waiter('table_exists').wait(TableName=DYNAMODB_TABLE)

init_localstack()

@app.route('/upload', methods=['POST'])
def upload_image():
    try:
        file = request.files['image']
        description = request.form['description']
        user = request.form['user']
        
        if file and description and user:
            image_id = str(uuid.uuid4())
            filename = file.filename
            mime_type, _ = mimetypes.guess_type(filename)
            
            # Upload image to S3
            s3_client.put_object(
                Bucket=S3_BUCKET,
                Key=image_id,
                Body=file,
                ContentType=mime_type
            )
            
            # Save metadata in DynamoDB
            table = dynamodb_resource.Table(DYNAMODB_TABLE)
            table.put_item(Item={
                'image_id': image_id,
                'description': description,
                'user': user
            })

            return jsonify({'message': 'Image uploaded successfully', 'image_id': image_id}), 201
        else:
            return jsonify({'error': 'Invalid data'}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/images', methods=['GET'])
def list_images():
    try:
        filters = {key: request.args[key] for key in ['description', 'user'] if key in request.args}
        table = dynamodb_resource.Table(DYNAMODB_TABLE)
        
        # Query DynamoDB for metadata based on filters
        response = table.scan(FilterExpression=" and ".join([f"#{key} = :{key}" for key in filters]))
        items = response['Items']
        
        return jsonify({'images': items}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# View or download an image
@app.route('/image/<image_id>', methods=['GET'])
def download_image(image_id):
    try:
        # Fetch image from S3
        s3_client.download_file(S3_BUCKET, image_id, f'./{image_id}')
        return send_from_directory(os.getcwd(), image_id, as_attachment=True)
    except Exception as e:
        return jsonify({'error': str(e)}), 404

# Delete an image
@app.route('/image/<image_id>', methods=['DELETE'])
def delete_image(image_id):
    try:
        # Delete image from S3
        s3_client.delete_object(Bucket=S3_BUCKET, Key=image_id)
        
        # Delete metadata from DynamoDB
        table = dynamodb_resource.Table(DYNAMODB_TABLE)
        table.delete_item(Key={'image_id': image_id})
        
        return jsonify({'message': 'Image deleted successfully'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 404

if __name__ == '__main__':
    app.run(debug=True, host="0.0.0.0")
