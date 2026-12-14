#!/bin/bash

SECRET_NAME="devops/jenkins/tokens"
ZSHRC_FILE="$HOME/.myzshrc"

# 1. Ensure the target file exists so grep doesn't throw errors
touch "$ZSHRC_FILE"

echo "Fetching '$SECRET_NAME' from AWS Secrets Manager..."

# 2. Fetch the raw JSON string from AWS Secrets Manager
SECRET_JSON=$(aws --profile default secretsmanager get-secret-value \
    --secret-id "$SECRET_NAME" \
    --query 'SecretString' \
    --output text)

# Safely exit if the AWS command failed or returned nothing
if [ $? -ne 0 ] || [ -z "$SECRET_JSON" ]; then
    echo "Error: Failed to fetch the secret from AWS."
    exit 1
fi

# 3. Parse JSON into Key/Value pairs and process them line by line
# jq converts {"KEY":"VALUE"} into "KEY VALUE"
echo "$SECRET_JSON" | jq -r 'to_entries[] | "\(.key) \(.value)"' | while read -r KEY VALUE; do
    
    # 4. Check if the key already exists in the file (matches exact start of line)
    if grep -q "^export ${KEY}=" "$ZSHRC_FILE"; then
        echo "Skipping: $KEY is already exported in $ZSHRC_FILE"
    else
        # 5. Append to file, wrapping the value in quotes for shell safety
        echo "export ${KEY}=\"${VALUE}\"" >> "$ZSHRC_FILE"
        echo "Added: $KEY to $ZSHRC_FILE"
    fi

done

echo "----------------------------------------"
echo "Update complete! Run 'source $ZSHRC_FILE' to load the variables into your current session."