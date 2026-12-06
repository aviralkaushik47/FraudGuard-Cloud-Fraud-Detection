FROM maven:3-eclipse-temurin-21 AS build
WORKDIR /src

COPY pom.xml .
COPY src/main/ src/main/
RUN mvn -B -ntp -DskipTests -DincludeScope=runtime package \
    org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /src/target/classes/ ./classes/
COPY --from=build /src/target/dependency/ ./lib/
USER 65532:65532
EXPOSE 8073
CMD ["java", "-cp", "classes:lib/*", "fgblocklist.BlocklistService"]
