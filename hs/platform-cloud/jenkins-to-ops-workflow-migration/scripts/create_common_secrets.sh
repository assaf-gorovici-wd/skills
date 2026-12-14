#!/bin/bash

SECRET_NAME="devops/jenkins/tokens"

# 1. Define all required environment variables in an array
REQUIRED_VARS=(
    HIREDSCORE_JENKINS_NG_TOKEN
    HIREDSCORE_JENKINS_NG_HOST
    HIREDSCORE_JENKINS_EU_PRODUCTION_TOKEN
    HIREDSCORE_JENKINS_EU_PRODUCTION_HOST
    HIREDSCORE_JENKINS_EU_PREPROD_HOST
    HIREDSCORE_JENKINS_EU_PREPROD_TOKEN
    HIREDSCORE_JENKINS_US_DEV_TOKEN
    HIREDSCORE_JENKINS_US_DEV_HOST
    HIREDSCORE_JENKINS_PROD_TOKEN
    HIREDSCORE_JENKINS_PROD_HOST
    HIREDSCORE_JENKINS_HS_TOKEN
    HIREDSCORE_JENKINS_HS_HOST
)

# 2. Check that all required variables are set and not empty
MISSING_VARS=()
for var in "${REQUIRED_VARS[@]}"; do
    # Use indirect reference ${!var} to check the value of the variable named in $var
    if [ -z "${!var}" ]; then
        MISSING_VARS+=("$var")
    fi
done

# If any variables are missing, exit without making changes
if [ ${#MISSING_VARS[@]} -ne 0 ]; then
    echo "Error: The following environment variables are missing or empty:"
    printf '  - %s\n' "${MISSING_VARS[@]}"
    echo "Aborting secret creation/update."
    exit 1
fi

echo "All required variables are present. Proceeding..."

# 3. Generate the JSON payload mapping your exported variables
SECRET_PAYLOAD=$(jq -n -c '{
    HIREDSCORE_JENKINS_NG_TOKEN: env.HIREDSCORE_JENKINS_NG_TOKEN,
    HIREDSCORE_JENKINS_NG_HOST: env.HIREDSCORE_JENKINS_NG_HOST,
    HIREDSCORE_JENKINS_EU_PRODUCTION_TOKEN: env.HIREDSCORE_JENKINS_EU_PRODUCTION_TOKEN,
    HIREDSCORE_JENKINS_EU_PRODUCTION_HOST: env.HIREDSCORE_JENKINS_EU_PRODUCTION_HOST,
    HIREDSCORE_JENKINS_EU_PREPROD_HOST: env.HIREDSCORE_JENKINS_EU_PREPROD_HOST,
    HIREDSCORE_JENKINS_EU_PREPROD_TOKEN: env.HIREDSCORE_JENKINS_EU_PREPROD_TOKEN,
    HIREDSCORE_JENKINS_US_DEV_TOKEN: env.HIREDSCORE_JENKINS_US_DEV_TOKEN,
    HIREDSCORE_JENKINS_US_WEST_DEV_TOKEN: env.HIREDSCORE_JENKINS_US_WEST_DEV_TOKEN,
    HIREDSCORE_JENKINS_US_DEV_HOST: env.HIREDSCORE_JENKINS_US_DEV_HOST,
    HIREDSCORE_JENKINS_US_WEST_DEV_HOST: env.HIREDSCORE_JENKINS_US_WEST_DEV_HOST,
    HIREDSCORE_JENKINS_PROD_TOKEN: env.HIREDSCORE_JENKINS_PROD_TOKEN,
    HIREDSCORE_JENKINS_PROD_HOST: env.HIREDSCORE_JENKINS_PROD_HOST,
    HIREDSCORE_JENKINS_HS_TOKEN: env.HIREDSCORE_JENKINS_HS_TOKEN,
    HIREDSCORE_JENKINS_HS_HOST: env.HIREDSCORE_JENKINS_HS_HOST
}')

# 4. Check if the secret exists and create/update accordingly
if aws --profile default secretsmanager describe-secret --secret-id "$SECRET_NAME" >/dev/null 2>&1; then
    echo "Secret '$SECRET_NAME' exists. Updating..."
    aws --profile default secretsmanager put-secret-value \
        --secret-id "$SECRET_NAME" \
        --secret-string "$SECRET_PAYLOAD" | jq .
else
    echo "Secret '$SECRET_NAME' does not exist. Creating..."
    aws --profile default secretsmanager create-secret \
        --name "$SECRET_NAME" \
        --secret-string "$SECRET_PAYLOAD" | jq .
fi