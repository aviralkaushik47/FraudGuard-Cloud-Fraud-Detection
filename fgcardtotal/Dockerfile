#restore and compile in the SDK image
FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /source
COPY src/CardTotal.csproj src/
RUN dotnet restore src/CardTotal.csproj
COPY src/ src/
RUN dotnet publish src/CardTotal.csproj -c Release --no-restore -o /app

#the final image only needs the published app and the ASP.NET runtime
FROM mcr.microsoft.com/dotnet/aspnet:10.0
WORKDIR /app
COPY --from=build /app/ ./
USER $APP_UID
EXPOSE 8074
ENTRYPOINT ["dotnet", "CardTotal.dll"]
