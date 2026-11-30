# DLQ replay

1. Inspect without deleting:

   ```bash
   aws sqs receive-message \
     --queue-url "$(aws sqs get-queue-url --queue-name imgopt-jobs-dlq-prod --query QueueUrl --output text)" \
     --max-number-of-messages 5
   ```

2. Find the job id in the S3 event body and check the DynamoDB item:

   ```bash
   aws dynamodb get-item \
     --table-name imgopt-jobs-prod \
     --key '{"PK":{"S":"JOB#<id>"},"SK":{"S":"META"}}' \
     --consistent-read
   ```

3. If the job is `failed` or `succeeded`, discard the message. If the worker is
   healthy and the job is stuck in `pending_upload`, replay by sending the same
   body to the main queue:

   ```bash
   aws sqs send-message --queue-url "$QUEUE_URL" --message-body "$(cat body.json)"
   ```

4. Delete the original only after the replay is accepted. Never edit a job from
   `succeeded` back to `processing`.

The worker is idempotent: output keys are deterministic and the DynamoDB update
is conditional on `status = processing`.
