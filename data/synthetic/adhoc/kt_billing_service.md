# Billing service handover

The billing service is a Spring Boot application. It publishes invoice events to Kafka.

Deployment is done through the nightly Jenkins job. The job needs a service account that only the platform team can create.

Known quirk: the invoice export endpoint times out for accounts with more than 50,000 invoices. Use the batch export instead.
