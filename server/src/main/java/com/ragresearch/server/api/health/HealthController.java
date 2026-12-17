package com.ragresearch.server.api.health;

import com.ragresearch.server.api.common.ApiResponse;
import com.ragresearch.server.config.AppProperties;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
public class HealthController {

    private final AppProperties appProperties;

    public HealthController(AppProperties appProperties) {
        this.appProperties = appProperties;
    }

    @GetMapping("/health")
    public ApiResponse<HealthData> health() {
        HealthData data = new HealthData(
                "ok",
                appProperties.name(),
                appProperties.version(),
                appProperties.environment()
        );
        return ApiResponse.success(data);
    }
}
