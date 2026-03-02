param(
    [string]$BaseUrl = "http://127.0.0.1:8000",
    [string]$JwtA = "",
    [string]$JwtB = "",
    [string]$AdminJwtA = "",
    [switch]$RunRateLimit,
    [switch]$RunConcurrentCreditRace,
    [switch]$RunCrossTenantCheck
)

function Invoke-Case {
    param(
        [string]$Name,
        [string]$Method,
        [string]$Url,
        [hashtable]$Headers = @{},
        [object]$Body = $null,
        [int[]]$ExpectedStatus = @(200)
    )

    try {
        if ($null -ne $Body) {
            $json = ($Body | ConvertTo-Json -Depth 8)
            $response = Invoke-WebRequest -Method $Method -Uri $Url -Headers $Headers -Body $json -ContentType "application/json" -UseBasicParsing
        } else {
            $response = Invoke-WebRequest -Method $Method -Uri $Url -Headers $Headers -UseBasicParsing
        }

        $status = [int]$response.StatusCode
        $ok = $ExpectedStatus -contains $status
        $tag = if ($ok) { "PASS" } else { "FAIL" }
        Write-Host "[$tag] $Name -> $status"
        if (-not $ok) {
            Write-Host "       Expected: $($ExpectedStatus -join ', ')"
            Write-Host "       Body: $($response.Content)"
        }
    }
    catch {
        $status = 0
        $body = ""
        if ($_.Exception.Response) {
            $status = [int]$_.Exception.Response.StatusCode.value__
            try {
                $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
                $body = $reader.ReadToEnd()
                $reader.Close()
            } catch {}
        }
        $ok = $ExpectedStatus -contains $status
        $tag = if ($ok) { "PASS" } else { "FAIL" }
        Write-Host "[$tag] $Name -> $status"
        if (-not $ok) {
            Write-Host "       Expected: $($ExpectedStatus -join ', ')"
            if ($body) {
                Write-Host "       Body: $body"
            }
        }
    }
}

Write-Host "=== NexusAPI Failure Mode Checklist ==="
Write-Host "BaseUrl: $BaseUrl"

Invoke-Case -Name "Health check" -Method "GET" -Url "$BaseUrl/health" -ExpectedStatus @(200, 503)
Invoke-Case -Name "Missing JWT on /me" -Method "GET" -Url "$BaseUrl/me" -ExpectedStatus @(401)
Invoke-Case -Name "Tampered JWT on /me" -Method "GET" -Url "$BaseUrl/me" -Headers @{ Authorization = "Bearer tampered.token.value" } -ExpectedStatus @(401)

if ($JwtA) {
    $authA = @{ Authorization = "Bearer $JwtA" }

    Invoke-Case -Name "Analyse text too short" -Method "POST" -Url "$BaseUrl/api/analyse" -Headers $authA -Body @{ text = "tiny" } -ExpectedStatus @(422)
    Invoke-Case -Name "Analyse missing text" -Method "POST" -Url "$BaseUrl/api/analyse" -Headers $authA -Body @{ } -ExpectedStatus @(422)
    Invoke-Case -Name "Analyse text too long" -Method "POST" -Url "$BaseUrl/api/analyse" -Headers $authA -Body @{ text = ("a" * 2001) } -ExpectedStatus @(422)
    Invoke-Case -Name "Unknown job id" -Method "GET" -Url "$BaseUrl/api/jobs/00000000-0000-0000-0000-000000000000" -Headers $authA -ExpectedStatus @(404)

    if ($RunRateLimit) {
        Write-Host "--- Rate limit stress (61 requests) ---"
        for ($i = 1; $i -le 61; $i++) {
            Invoke-Case -Name "RateLimit req #$i" -Method "POST" -Url "$BaseUrl/api/summarise" -Headers $authA -Body @{ text = "This request is for rate limiting verification and has enough length." } -ExpectedStatus @(200, 402, 429)
        }
    }

    if ($RunConcurrentCreditRace) {
        Write-Host "--- Concurrent credit deduction race (requires org to have exactly 25 credits) ---"
        $script = {
            param($u, $t)
            $h = @{ Authorization = "Bearer $t" }
            try {
                Invoke-WebRequest -Method POST -Uri "$u/api/analyse" -Headers $h -Body (@{ text = "This is a valid analysis payload for race-condition testing." } | ConvertTo-Json) -ContentType "application/json" -UseBasicParsing | Out-Null
                "200"
            } catch {
                if ($_.Exception.Response) {
                    [string]$_.Exception.Response.StatusCode.value__
                } else {
                    "error"
                }
            }
        }

        $job1 = Start-Job -ScriptBlock $script -ArgumentList $BaseUrl, $JwtA
        $job2 = Start-Job -ScriptBlock $script -ArgumentList $BaseUrl, $JwtA
        Wait-Job $job1, $job2 | Out-Null
        $r1 = Receive-Job $job1
        $r2 = Receive-Job $job2
        Remove-Job $job1, $job2
        Write-Host "Concurrent results: $r1, $r2 (expected one 200 and one 402)"
    }

    if ($RunCrossTenantCheck -and $JwtB) {
        Write-Host "--- Cross-tenant job isolation check ---"
        try {
            $summResp = Invoke-WebRequest -Method POST -Uri "$BaseUrl/api/summarise" -Headers $authA -Body (@{ text = "This payload creates a job to verify tenant access isolation rules." } | ConvertTo-Json) -ContentType "application/json" -UseBasicParsing
            $job = $summResp.Content | ConvertFrom-Json
            $authB = @{ Authorization = "Bearer $JwtB" }
            Invoke-Case -Name "Tenant B reads Tenant A job" -Method "GET" -Url "$BaseUrl/api/jobs/$($job.job_id)" -Headers $authB -ExpectedStatus @(404)
        } catch {
            Write-Host "[WARN] Could not create tenant A job for cross-tenant check."
        }
    }
}
else {
    Write-Host "[INFO] JwtA not provided; skipped authenticated failure tests."
}

if ($AdminJwtA) {
    Invoke-Case -Name "Admin grant credits (sanity)" -Method "POST" -Url "$BaseUrl/credits/grant" -Headers @{ Authorization = "Bearer $AdminJwtA" } -Body @{ amount = 10; reason = "failure-mode-checklist" } -ExpectedStatus @(200)
}

Write-Host "=== Checklist execution complete ==="