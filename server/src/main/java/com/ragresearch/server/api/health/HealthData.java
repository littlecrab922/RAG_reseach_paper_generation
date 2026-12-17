package com.ragresearch.server.api.health;

public record HealthData(String status, String service, String version, String environment) {
}
