package com.ragresearch.server.api.common;

import java.util.Map;

public record ApiError(String code, String message, Map<String, String> details) {
}
