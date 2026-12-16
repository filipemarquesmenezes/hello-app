FROM eclipse-temurin:25-jdk AS build
WORKDIR /workspace

COPY gradlew build.gradle settings.gradle ./
COPY gradle/ gradle/
COPY src/ src/
RUN ./gradlew --no-daemon bootJar

FROM eclipse-temurin:25-jre
WORKDIR /app

COPY --from=build /workspace/build/libs/*.jar app.jar
EXPOSE 80
CMD ["sh", "-c", "exec java -jar app.jar --server.port=${PORT:-80} --server.forward-headers-strategy=framework"]
