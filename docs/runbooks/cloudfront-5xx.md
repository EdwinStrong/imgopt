# CloudFront 5xx

1. Check the distribution and the Function URL:

   ```bash
   terraform -chdir=infra/envs/prod output distribution_id
   aws cloudfront get-distribution --id <id> --query Distribution.Status
   ```

2. Tail the API log group:

   ```bash
   aws logs tail /aws/lambda/imgopt-api-prod --follow --format short
   ```

3. Test the API through CloudFront and directly with SigV4 (from a role that can
   invoke the Function URL). A direct 200 and a CloudFront 5xx points to the
   origin request policy, OAC or Function URL permission.

4. A 502/503 from the Function URL usually means the adapter did not start. Check
   the artifact contains `run.sh` at the root with the executable bit, and that
   `AWS_LAMBDA_EXEC_WRAPPER` is `/opt/bootstrap`.

5. If a bad deploy caused it, redeploy the previous commit. Do not edit Lambda
   environment variables in the console; Terraform will revert them.
