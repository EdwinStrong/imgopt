# Stuck job

Symptoms: the UI polls for more than two minutes, or `stage` stops changing.

1. Read the job:

   ```bash
   aws dynamodb get-item --table-name imgopt-jobs-prod \
     --key '{"PK":{"S":"JOB#<id>"},"SK":{"S":"META"}}' --consistent-read
   ```

2. If `status = pending_upload` and the upload object exists, the S3 event was
   lost. Check the bucket notification and queue policy, then replay the event or
   re-upload.

3. If `status = processing` and `processingStartedAt` is older than the worker
   timeout:
   - check the worker log group `/aws/lambda/imgopt-worker-prod`;
   - check the queue's `ApproximateAgeOfOldestMessage`;
   - if the message is gone, reset the job to `pending_upload` with a conditional
     update and publish a new S3 event.

4. Do not set `succeeded` manually; the variant keys may not exist.

5. If the image itself is the problem, let the worker fail it. The UI returns
   `failed` and the user can retry with another file.
