data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  state_name = "${var.project_name}-tfstate-${local.account_id}"
  oidc_arn = var.create_oidc_provider ? (
    aws_iam_openid_connect_provider.github[0].arn
  ) : data.aws_iam_openid_connect_provider.github[0].arn

  # Repositories created after 2026-07-15 emit immutable OIDC subjects of the
  # form repo:OWNER@OWNER_ID/REPO@REPO_ID:... instead of repo:OWNER/REPO:...
  # Setting both IDs keeps the trust policies aligned with what GitHub sends.
  github_subject = (
    var.github_owner_id != null && var.github_repo_id != null
    ? "repo:${var.github_owner}@${var.github_owner_id}/${var.github_repo}@${var.github_repo_id}"
    : "repo:${var.github_owner}/${var.github_repo}"
  )
}

resource "aws_s3_bucket" "state" {
  bucket = local.state_name
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket = aws_s3_bucket.state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "state_tls" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = data.aws_iam_policy_document.state_tls.json

  depends_on = [aws_s3_bucket_public_access_block.state]
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 1 : 0

  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 0 : 1
  url   = "https://token.actions.githubusercontent.com"
}

data "aws_iam_policy_document" "assume_dev" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # The deploy job runs in the develop environment; web-publish keeps the
    # branch subject because it does not need environment secrets.
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "${local.github_subject}:ref:refs/heads/main",
        "${local.github_subject}:environment:develop",
      ]
    }
  }
}

data "aws_iam_policy_document" "assume_plan" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # The plan workflow runs in the develop environment on main. It never
    # checks out a pull request head, so a PR-triggered workflow can never
    # assume it.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "${local.github_subject}:ref:refs/heads/main",
        "${local.github_subject}:environment:develop",
      ]
    }
  }
}

data "aws_iam_policy_document" "assume_prod" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${local.github_subject}:environment:production"]
    }
  }
}

data "aws_iam_policy_document" "deploy_boundary" {
  statement {
    sid       = "AllowProjectServices"
    actions   = ["*"]
    resources = ["*"]
  }

  # A permissions boundary can only cap the role, so it allows the project
  # services and then removes the primitives that turn a compromised deploy
  # into account administration.
  statement {
    sid    = "DenyPrivilegeEscalation"
    effect = "Deny"
    actions = [
      "account:*",
      "iam:*",
      "organizations:*",
      "sts:AssumeRole",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "deploy_boundary" {
  name        = "${var.project_name}-deploy-boundary"
  description = "Caps the API and worker execution roles so they cannot become account administrators."
  policy      = data.aws_iam_policy_document.deploy_boundary.json
}

data "aws_iam_policy_document" "deploy" {
  statement {
    sid     = "TerraformStateBucket"
    actions = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [
      aws_s3_bucket.state.arn,
    ]
  }

  statement {
    sid       = "TerraformStateObjects"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/*"]
  }

  statement {
    sid     = "ProjectS3"
    actions = ["s3:*"]
    resources = [
      "arn:aws:s3:::${var.project_name}-*",
    ]
  }

  statement {
    sid     = "ProjectDynamoDb"
    actions = ["dynamodb:*"]
    resources = [
      "arn:aws:dynamodb:${var.aws_region}:${local.account_id}:table/${var.project_name}-*",
    ]
  }

  statement {
    sid     = "ProjectSqs"
    actions = ["sqs:*"]
    resources = [
      "arn:aws:sqs:${var.aws_region}:${local.account_id}:${var.project_name}-*",
    ]
  }

  statement {
    sid     = "ProjectLambda"
    actions = ["lambda:*"]
    resources = [
      "arn:aws:lambda:${var.aws_region}:${local.account_id}:layer:${var.project_name}-*",
      "arn:aws:lambda:${var.aws_region}:${local.account_id}:function:${var.project_name}-*",
      "arn:aws:lambda:${var.aws_region}:${local.account_id}:event-source-mapping:*",
    ]
  }

  statement {
    sid       = "PublicLambdaLayers"
    actions   = ["lambda:GetLayerVersion"]
    resources = ["arn:aws:lambda:${var.aws_region}:*:layer:*"]
  }

  statement {
    sid     = "ProjectSsmParameters"
    actions = ["ssm:*"]
    resources = [
      "arn:aws:ssm:${var.aws_region}:${local.account_id}:parameter/${var.project_name}/*",
    ]
  }

  statement {
    sid       = "ProjectSsmList"
    actions   = ["ssm:DescribeParameters"]
    resources = ["*"]
  }

  statement {
    sid     = "ProjectLogs"
    actions = ["logs:*"]
    resources = [
      "arn:aws:logs:${var.aws_region}:${local.account_id}:log-group:/aws/lambda/${var.project_name}-*",
    ]
  }

  statement {
    sid = "ProjectLogsList"
    actions = [
      "logs:ListTagsLogGroup",
      "logs:ListTagsForResource",
      "logs:GetLogGroupFields",
      "logs:DescribeLogStreams",
      "logs:DescribeLogGroups",
    ]
    resources = ["*"]
  }

  statement {
    sid     = "ProjectCloudWatch"
    actions = ["cloudwatch:*"]
    resources = [
      "arn:aws:cloudwatch:${var.aws_region}:${local.account_id}:alarm:${var.project_name}-*",
      "arn:aws:cloudwatch::${local.account_id}:dashboard/${var.project_name}-*",
    ]
  }

  statement {
    sid = "ProjectCloudWatchList"
    actions = [
      "cloudwatch:ListDashboards",
      "cloudwatch:DescribeAlarms",
      "cloudwatch:DescribeAlarmHistory",
    ]
    resources = ["*"]
  }

  statement {
    sid     = "ProjectSns"
    actions = ["sns:*"]
    resources = [
      "arn:aws:sns:${var.aws_region}:${local.account_id}:${var.project_name}-*",
    ]
  }

  statement {
    sid = "ProjectAcmCertificates"
    actions = [
      "acm:RenewCertificate",
      "acm:RemoveTagsFromCertificate",
      "acm:ListTagsForCertificate",
      "acm:GetCertificate",
      "acm:DescribeCertificate",
      "acm:DeleteCertificate",
      "acm:AddTagsToCertificate",
    ]
    resources = [
      "arn:aws:acm:${var.aws_region}:${local.account_id}:certificate/*",
    ]
  }

  statement {
    sid       = "ProjectCloudFront"
    actions   = ["cloudfront:*"]
    resources = ["*"]
  }

  statement {
    sid       = "ProjectAcmCreate"
    actions   = ["acm:RequestCertificate", "acm:ListCertificates"]
    resources = ["*"]
  }

  statement {
    sid       = "ProjectBudgets"
    actions   = ["budgets:*"]
    resources = ["*"]
  }

  statement {
    sid       = "ProjectTags"
    actions   = ["tag:*"]
    resources = ["*"]
  }

  statement {
    sid       = "Identity"
    actions   = ["sts:GetCallerIdentity"]
    resources = ["*"]
  }

  statement {
    sid     = "ProjectRoleRead"
    actions = ["iam:Get*", "iam:List*"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-*",
      "arn:aws:iam::${local.account_id}:policy/${var.project_name}-*",
    ]
  }

  # Terraform only manages the API and worker execution roles. Keeping the
  # deploy role away from its own role (and from the plan/prod roles) removes
  # the easiest path from a compromised deploy to account administration.
  statement {
    sid = "ProjectRolePolicy"
    actions = [
      "iam:DeleteRole",
      "iam:DeleteRolePolicy",
      "iam:GetRolePolicy",
      "iam:PutRolePolicy",
      "iam:TagRole",
      "iam:UntagRole",
      "iam:UpdateRole",
    ]
    resources = [
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-api-*",
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-worker-*",
    ]
  }

  statement {
    sid     = "ProjectRoleCreation"
    actions = ["iam:CreateRole"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-api-*",
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-worker-*",
    ]

    condition {
      test     = "ArnEquals"
      variable = "iam:PermissionsBoundary"
      values   = [aws_iam_policy.deploy_boundary.arn]
    }
  }

  statement {
    sid     = "ProjectRoleBoundary"
    actions = ["iam:PutRolePermissionsBoundary"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-api-*",
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-worker-*",
    ]

    condition {
      test     = "ArnEquals"
      variable = "iam:PermissionsBoundary"
      values   = [aws_iam_policy.deploy_boundary.arn]
    }
  }

  statement {
    sid     = "PassProjectRolesToLambda"
    actions = ["iam:PassRole"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-api-*",
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-worker-*",
    ]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "dev" {
  name               = "${var.project_name}-deploy-dev"
  assume_role_policy = data.aws_iam_policy_document.assume_dev.json
}

resource "aws_iam_role" "plan" {
  name               = "${var.project_name}-plan"
  assume_role_policy = data.aws_iam_policy_document.assume_plan.json
}

resource "aws_iam_role" "prod" {
  name               = "${var.project_name}-deploy-prod"
  assume_role_policy = data.aws_iam_policy_document.assume_prod.json
}

data "aws_iam_policy_document" "state_read" {
  statement {
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.state.arn}/*"]
  }

  # Terraform 1.10+ uses an S3 lock file. Plan needs to create and release it,
  # but never to write the state itself.
  statement {
    sid     = "TerraformStateLock"
    actions = ["s3:PutObject", "s3:DeleteObject"]
    resources = [
      "${aws_s3_bucket.state.arn}/envs/dev/terraform.tfstate.tflock",
      "${aws_s3_bucket.state.arn}/envs/prod/terraform.tfstate.tflock",
    ]
  }
}

# The plan role only runs on trusted main, so it reads the metadata Terraform
# needs to refresh. It deliberately has no object reads on uploads/outputs and
# no item operations on DynamoDB.
data "aws_iam_policy_document" "plan_read" {
  statement {
    sid = "ProjectS3Metadata"
    actions = [
      "s3:GetAccelerateConfiguration",
      "s3:GetAnalyticsConfiguration",
      "s3:GetBucketAcl",
      "s3:GetBucketCORS",
      "s3:GetBucketLocation",
      "s3:GetBucketLogging",
      "s3:GetBucketNotification",
      "s3:GetBucketObjectLockConfiguration",
      "s3:GetBucketOwnershipControls",
      "s3:GetBucketPolicy",
      "s3:GetBucketPolicyStatus",
      "s3:GetBucketPublicAccessBlock",
      "s3:GetBucketRequestPayment",
      "s3:GetBucketTagging",
      "s3:GetBucketVersioning",
      "s3:GetBucketWebsite",
      "s3:GetEncryptionConfiguration",
      "s3:GetIntelligentTieringConfiguration",
      "s3:GetInventoryConfiguration",
      "s3:GetLifecycleConfiguration",
      "s3:GetMetricsConfiguration",
      "s3:GetReplicationConfiguration",
      "s3:ListBucket",
      "s3:ListBucketMultipartUploads",
      "s3:ListBucketVersions",
    ]
    resources = ["arn:aws:s3:::${var.project_name}-*"]
  }

  statement {
    sid = "ProjectDynamoDbMetadata"
    actions = [
      "dynamodb:DescribeContinuousBackups",
      "dynamodb:DescribeContributorInsights",
      "dynamodb:DescribeKinesisStreamingDestination",
      "dynamodb:DescribeTable",
      "dynamodb:DescribeTableReplicaAutoScaling",
      "dynamodb:DescribeTimeToLive",
      "dynamodb:GetResourcePolicy",
      "dynamodb:ListTagsOfResource",
    ]
    resources = [
      "arn:aws:dynamodb:${var.aws_region}:${local.account_id}:table/${var.project_name}-*",
    ]
  }

  statement {
    sid = "ProjectSqsMetadata"
    actions = [
      "sqs:GetQueueAttributes",
      "sqs:GetQueueUrl",
      "sqs:ListQueueTags",
    ]
    resources = [
      "arn:aws:sqs:${var.aws_region}:${local.account_id}:${var.project_name}-*",
    ]
  }

  statement {
    sid = "ProjectLambdaMetadata"
    actions = [
      "lambda:GetFunction",
      "lambda:GetFunctionCodeSigningConfig",
      "lambda:GetFunctionConcurrency",
      "lambda:GetFunctionConfiguration",
      "lambda:GetFunctionEventInvokeConfig",
      "lambda:GetFunctionRecursionConfig",
      "lambda:GetFunctionUrlConfig",
      "lambda:GetPolicy",
      "lambda:GetRuntimeManagementConfig",
      "lambda:ListTags",
      "lambda:ListVersionsByFunction",
    ]
    resources = [
      "arn:aws:lambda:${var.aws_region}:${local.account_id}:function:${var.project_name}-*",
    ]
  }

  statement {
    sid       = "ProjectLambdaEventSources"
    actions   = ["lambda:GetEventSourceMapping", "lambda:ListTags"]
    resources = ["arn:aws:lambda:${var.aws_region}:${local.account_id}:event-source-mapping:*"]
  }

  statement {
    sid     = "ProjectIamMetadata"
    actions = ["iam:Get*", "iam:List*"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/${var.project_name}-*",
      "arn:aws:iam::${local.account_id}:policy/${var.project_name}-*",
    ]
  }

  statement {
    sid = "ProjectSsmMetadata"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParameterHistory",
      "ssm:GetParameters",
      "ssm:GetParametersByPath",
      "ssm:ListTagsForResource",
    ]
    resources = [
      "arn:aws:ssm:${var.aws_region}:${local.account_id}:parameter/${var.project_name}/*",
    ]
  }

  statement {
    sid       = "ProjectSsmList"
    actions   = ["ssm:DescribeParameters"]
    resources = ["*"]
  }

  # DescribeLogGroups and DescribeAlarms do not support resource-level
  # permissions; neither action returns log or metric contents.
  statement {
    sid = "ProjectLogsMetadata"
    actions = [
      "logs:DescribeLogGroups",
      "logs:DescribeLogStreams",
      "logs:GetLogGroupFields",
      "logs:ListTagsForResource",
      "logs:ListTagsLogGroup",
    ]
    resources = ["*"]
  }

  statement {
    sid = "ProjectCloudWatchMetadata"
    actions = [
      "cloudwatch:DescribeAlarmHistory",
      "cloudwatch:DescribeAlarms",
      "cloudwatch:GetDashboard",
      "cloudwatch:ListDashboards",
      "cloudwatch:ListTagsForResource",
    ]
    resources = ["*"]
  }

  statement {
    sid = "ProjectSnsMetadata"
    actions = [
      "sns:GetSubscriptionAttributes",
      "sns:GetTopicAttributes",
      "sns:ListSubscriptionsByTopic",
      "sns:ListTagsForResource",
    ]
    resources = [
      "arn:aws:sns:${var.aws_region}:${local.account_id}:${var.project_name}-*",
    ]
  }

  statement {
    sid       = "ProjectAcmMetadata"
    actions   = ["acm:DescribeCertificate", "acm:GetCertificate", "acm:ListCertificates", "acm:ListTagsForCertificate"]
    resources = ["*"]
  }

  statement {
    sid       = "ProjectCloudFrontMetadata"
    actions   = ["cloudfront:Describe*", "cloudfront:Get*", "cloudfront:List*"]
    resources = ["*"]
  }

  statement {
    sid       = "ProjectBudgetsMetadata"
    actions   = ["budgets:Describe*", "budgets:ViewBudget"]
    resources = ["*"]
  }

  statement {
    sid       = "ProjectTags"
    actions   = ["tag:GetResources"]
    resources = ["*"]
  }

  statement {
    sid       = "Identity"
    actions   = ["sts:GetCallerIdentity"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "plan_state" {
  name   = "${var.project_name}-plan-state"
  role   = aws_iam_role.plan.id
  policy = data.aws_iam_policy_document.state_read.json
}

resource "aws_iam_role_policy" "plan_read" {
  name   = "${var.project_name}-plan-read"
  role   = aws_iam_role.plan.id
  policy = data.aws_iam_policy_document.plan_read.json
}

resource "aws_iam_role_policy" "dev" {
  name   = "${var.project_name}-deploy"
  role   = aws_iam_role.dev.id
  policy = data.aws_iam_policy_document.deploy.json
}

resource "aws_iam_role_policy" "prod" {
  name   = "${var.project_name}-deploy"
  role   = aws_iam_role.prod.id
  policy = data.aws_iam_policy_document.deploy.json
}

resource "aws_budgets_budget" "monthly" {
  count = var.budget_alert_email != "" ? 1 : 0

  name         = "${var.project_name}-monthly"
  budget_type  = "COST"
  limit_amount = var.budget_limit_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 50
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }
}
