import jenkins.model.Jenkins
import hudson.model.User
import jenkins.security.ApiTokenProperty

// Define the user (must match the Google SSO email/ID or service account)
def userName = "robot@hiredscore.com"
def tokenName = "Automation-Token"

// Fetch or create the user in Jenkins' internal database
def user = User.get(userName, true, Collections.emptyMap())
def apiTokenProperty = user.getProperty(ApiTokenProperty.class)

if (apiTokenProperty == null) {
    apiTokenProperty = new ApiTokenProperty()
    user.addProperty(apiTokenProperty)
}

// Generate the new token
def tokenResult = apiTokenProperty.tokenStore.generateNewToken(tokenName)
user.save()

// Output the token so your deployment pipeline can capture it
// NOTE: This plain text value is only visible once right after creation
println "User: ${userName}"
println "TokenValue: ${tokenResult.plainValue}"