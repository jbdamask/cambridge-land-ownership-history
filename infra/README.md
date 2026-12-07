# Infrastructure

`source-store.yaml` is a CloudFormation template for the source store bucket: one private S3 bucket, `cambridge-land-ownership-history-sources`, in John's AWS sandbox (profile `sandbox`, region `us-east-1`). The bucket blocks all public access, encrypts with SSE-S3, keeps every version of every object and refuses requests that do not use TLS. Its name, region and AWS profile are `source_bucket`, `source_region` and `source_profile` in `config/paths.json`. How `landmap.store` uses it, with the local cache, is in docs/DATA.md "Source store".

Credentials come from the `sandbox` profile only. No key goes in this repo.

Spend cap: $10 a month (infinite-source/PROJECT.md "Spend"). At about $0.023 a GB-month, 20 GB costs about $0.50 a month.

## Deploy or update

```
aws cloudformation deploy --profile sandbox --stack-name cambridge-land-ownership-history-source-store --template-file infra/source-store.yaml --tags project=cambridge-land-ownership-history
```

## Check

```
aws cloudformation describe-stacks --profile sandbox --stack-name cambridge-land-ownership-history-source-store --query 'Stacks[0].StackStatus'
```

## Delete

Deleting the stack leaves the bucket and its files in place (`DeletionPolicy: Retain`), so no saved copy is lost by accident:

```
aws cloudformation delete-stack --profile sandbox --stack-name cambridge-land-ownership-history-source-store
```

To remove the bucket as well, which only John decides, empty it of every object version and delete marker first (for example in the S3 console with "Empty"), then:

```
aws s3api delete-bucket --profile sandbox --bucket cambridge-land-ownership-history-sources
```
