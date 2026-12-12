# Azure Functions with Cosmos DB: PoC guide

Use this guide when an engineer from a Java and Spring Boot background builds a short PoC on Azure.

- Start with one HTTP triggered function. Keep the first demo small.
- Model order events as documents in Cosmos DB, partitioned by order id.
- Deploy with Terraform so the setup can be repeated.
- Plan the demo with the product owner at least two days before the delivery date.
