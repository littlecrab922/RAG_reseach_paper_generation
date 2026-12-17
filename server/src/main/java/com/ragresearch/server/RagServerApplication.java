package com.ragresearch.server;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

@SpringBootApplication
@ConfigurationPropertiesScan
public class RagServerApplication {

    public static void main(String[] args) {
        SpringApplication.run(RagServerApplication.class, args);
    }
}
